"""Fetch bounded page text through a DNS-validated, pinned connection."""

import asyncio
import socket
from collections.abc import Awaitable, Callable, Sequence
from html.parser import HTMLParser
from ipaddress import IPv4Address, IPv4Network, IPv6Address, IPv6Network, ip_address

import httpx

from conductor.tools.schemas import FetchOutput, ToolFailure

Resolver = Callable[[str, int], Awaitable[Sequence[str]]]
REDIRECTS = {301, 302, 303, 307, 308}
MAX_BYTES = 256_000
BLOCKED_HOSTS = {"localhost", "metadata", "metadata.google.internal", "instance-data"}
METADATA_ADDRESSES = {"168.63.129.16", "169.254.169.254", "169.254.170.2", "100.100.100.200"}
SPECIAL_V4_NETWORKS = (IPv4Network("192.0.0.0/24"), IPv4Network("192.88.99.0/24"))
TRANSITION_NETWORKS = tuple(
    IPv6Network(network) for network in ("64:ff9b::/96", "64:ff9b:1::/48", "2001::/32", "2002::/16")
)


def _public(value: str) -> IPv4Address | IPv6Address:
    try:
        address = ip_address(value)
    except ValueError:
        raise ToolFailure("unsafe_address", "Destination address cannot be verified.") from None
    if isinstance(address, IPv6Address):
        if address.scope_id is not None or any(
            address in network for network in TRANSITION_NETWORKS
        ):
            raise ToolFailure("unsafe_address", "Destination address is not public.")
        if address.ipv4_mapped is not None:
            address = address.ipv4_mapped
    if (
        not address.is_global
        or address.is_private
        or address.is_multicast
        or address.is_reserved
        or address.is_loopback
        or address.is_link_local
        or address.is_unspecified
        or (isinstance(address, IPv6Address) and address.is_site_local)
        or (isinstance(address, IPv4Address) and any(address in net for net in SPECIAL_V4_NETWORKS))
        or str(address) in METADATA_ADDRESSES
    ):
        raise ToolFailure("unsafe_address", "Destination address is not public.")
    return address


def validate_url(value: str | httpx.URL) -> httpx.URL:
    if isinstance(value, str) and any(ord(char) < 32 or char == "\\" for char in value):
        raise ToolFailure("invalid_url", "URL contains an invalid character.")
    try:
        url = httpx.URL(value)
    except (ValueError, httpx.InvalidURL):
        raise ToolFailure("invalid_url", "URL is invalid.") from None
    if url.scheme not in ("http", "https") or not url.host or url.userinfo:
        raise ToolFailure("invalid_url", "Use an HTTP or HTTPS URL without credentials.")
    if url.port is not None and not 1 <= url.port <= 65535:
        raise ToolFailure("invalid_url", "URL port is invalid.")
    host = url.host.casefold().rstrip(".")
    if "%" in host or host in BLOCKED_HOSTS or host.endswith((".localhost", ".local")):
        raise ToolFailure("unsafe_address", "Destination hostname is not public.")
    try:
        ip_address(host)
    except ValueError:
        if host and all(char.isdigit() or char == "." for char in host):
            raise ToolFailure("unsafe_address", "Destination address cannot be verified.") from None
    else:
        _public(host)
    return url


async def resolve_host(host: str, port: int) -> Sequence[str]:
    records = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return tuple(str(record[4][0]) for record in records)


class _PageText(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._hidden = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("script", "style"):
            self._hidden += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style"):
            self._hidden = max(0, self._hidden - 1)

    def handle_data(self, data: str) -> None:
        if not self._hidden:
            self.parts.append(data)


class Fetcher:
    def __init__(
        self, resolver: Resolver = resolve_host, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self._resolver = resolver
        self._transport = transport

    async def _address(self, host: str, port: int) -> str:
        try:
            literal = ip_address(host)
        except ValueError:
            try:
                answers = await self._resolver(host, port)
            except OSError:
                raise ToolFailure(
                    "dns_failure", "Could not resolve page hostname.", retryable=True
                ) from None
            if not answers:
                raise ToolFailure(
                    "dns_failure", "Hostname has no usable addresses.", retryable=True
                )
            approved = [_public(answer) for answer in answers]
            return str(approved[0])
        return str(_public(str(literal)))

    async def fetch(self, value: str) -> FetchOutput:
        url = validate_url(value)
        try:
            for hop in range(6):
                address = await self._address(
                    url.raw_host.decode("ascii"), url.port or (443 if url.scheme == "https" else 80)
                )
                pinned = url.copy_with(host=address, fragment=None)
                # A fresh pool for each hop also keeps TLS identity tied to its original host.
                async with httpx.AsyncClient(
                    trust_env=False, follow_redirects=False, transport=self._transport
                ) as client:
                    async with client.stream(
                        "GET",
                        pinned,
                        headers={"Host": url.netloc.decode("ascii"), "Accept-Encoding": "identity"},
                        extensions={"sni_hostname": url.raw_host.decode("ascii")},
                    ) as response:
                        if response.status_code in REDIRECTS:
                            location = response.headers.get("location")
                            if not location or any(
                                ord(char) < 32 or char == "\\" for char in location
                            ):
                                raise ToolFailure(
                                    "invalid_redirect", "Redirect location is invalid."
                                )
                            if hop == 5:
                                raise ToolFailure(
                                    "redirect_limit", "Page exceeded the redirect limit."
                                )
                            try:
                                url = validate_url(url.join(location))
                            except httpx.InvalidURL:
                                raise ToolFailure(
                                    "invalid_redirect", "Redirect location is invalid."
                                ) from None
                            continue
                        if not response.is_success:
                            raise ToolFailure(
                                "page_http_error",
                                "Page returned a non-success status.",
                                retryable=response.status_code >= 500,
                            )
                        if (
                            response.headers.get("content-encoding", "identity").strip().lower()
                            != "identity"
                        ):
                            raise ToolFailure(
                                "unsupported_encoding", "Page used an unsupported content encoding."
                            )
                        return FetchOutput(url=str(url), text=await self._text(response))
        except httpx.TimeoutException:
            raise TimeoutError from None
        except httpx.HTTPError:
            raise ToolFailure("fetch_failed", "Could not fetch the page.", retryable=True) from None
        raise AssertionError("Unreachable redirect count")

    @staticmethod
    async def _text(response: httpx.Response) -> str:
        body = bytearray()
        # Mock/in-process transports can return an already buffered response.
        if response.is_stream_consumed:
            body.extend(response.content[:MAX_BYTES])
        else:
            async for chunk in response.aiter_raw():
                body.extend(chunk[: MAX_BYTES - len(body)])
                if len(body) >= MAX_BYTES:
                    break
        try:
            text = body.decode(response.encoding or "utf-8", errors="replace")
        except LookupError:
            text = body.decode("utf-8", errors="replace")
        if "html" in response.headers.get("content-type", "").lower():
            parser = _PageText()
            parser.feed(text)
            parser.close()
            text = " ".join(" ".join(parser.parts).split())
        return text[:8_000]
