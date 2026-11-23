import asyncio
import json
import ssl

import httpx
import pytest
from pydantic import SecretStr

from conductor.llm.live import LiveCalls
from conductor.tools.fetch import Fetcher
from conductor.tools.schemas import ToolFailure
from conductor.tools.search import TavilySearch

PUBLIC = "93.184.216.34"
PUBLIC_V6 = "2606:4700:4700::1111"


async def unexpected_dns(host, port):
    raise AssertionError("DNS must not run")


def unexpected_request(request):
    raise AssertionError("HTTP must not run")


@pytest.mark.parametrize(
    "value",
    [
        "file:///workspace/a",
        "gopher://fixture.example/",
        "https://a:b@fixture.example/",
        "http://127.0.0.1/",
        "http://0.0.0.0/",
        "http://10.0.0.1/",
        "http://172.16.0.5/",
        "http://192.168.0.2/",
        "http://169.254.169.254/",
        "http://100.100.100.200/",
        "http://168.63.129.16/",
        "http://metadata.google.internal/",
        "http://localhost./",
        "http://[::1]/",
        "http://[fc00::1]/",
        "http://[fe80::a]/",
        "http://[fd00:ec2::254]/",
        "http://[::ffff:127.0.0.1]/",
        "http://[64:ff9b::7f00:1]/",
        "http://[ff02::1]/",
        "http://127.1/",
        "http://2130706433/",
    ],
)
def test_rejects_unsafe_url_before_network(value):
    client = Fetcher(unexpected_dns, httpx.MockTransport(unexpected_request))
    with pytest.raises(ToolFailure) as error:
        asyncio.run(client.fetch(value))
    assert error.value.result.error in {"invalid_url", "unsafe_address"}


@pytest.mark.parametrize(
    "unsafe", ["127.0.0.1", "10.0.0.1", "169.254.169.254", "::1", "fe80::2", "fd00::1"]
)
def test_mixed_dns_answers_fail_closed(unsafe):
    async def resolve(host, port):
        return [PUBLIC, unsafe]

    client = Fetcher(resolve, httpx.MockTransport(unexpected_request))
    with pytest.raises(ToolFailure, match="unsafe_address"):
        asyncio.run(client.fetch("https://fixture.example/"))


@pytest.mark.parametrize("address", [PUBLIC, PUBLIC_V6])
def test_pins_ipv4_or_ipv6_and_preserves_host_and_tls_identity(address):
    seen = []

    async def resolve(host, port):
        seen.append((host, port))
        return [address] if len(seen) == 1 else ["127.0.0.1"]

    def request(call):
        assert call.url.host == address
        assert call.url.port == 8443
        assert call.headers["Host"] == "fixture.example:8443"
        assert call.extensions["sni_hostname"] == "fixture.example"
        assert call.headers["Accept-Encoding"] == "identity"
        return httpx.Response(
            200,
            text="<p>Text &amp; data</p><script>invisible</script>",
            headers={"content-type": "text/html"},
        )

    result = asyncio.run(
        Fetcher(resolve, httpx.MockTransport(request)).fetch("https://fixture.example:8443/page")
    )
    assert result.url == "https://fixture.example:8443/page"
    assert result.text == "Text & data"
    assert seen == [("fixture.example", 8443)]


@pytest.mark.parametrize("location", ["http://169.254.169.254/", "file:///private", "/relative"])
def test_rechecks_redirect_destination_and_rebound_hostname(location):
    resolutions = []
    requests = []

    async def resolve(host, port):
        resolutions.append(host)
        return [PUBLIC] if len(resolutions) == 1 else ["127.0.0.1"]

    def request(call):
        assert call.url.host == PUBLIC
        requests.append(call)
        return httpx.Response(302, headers={"location": location})

    with pytest.raises(ToolFailure) as error:
        asyncio.run(
            Fetcher(resolve, httpx.MockTransport(request)).fetch("https://fixture.example/start")
        )
    assert error.value.result.error in {"invalid_url", "unsafe_address"}
    assert len(requests) == 1
    assert len(resolutions) == (2 if location == "/relative" else 1)


def test_public_redirect_and_truncation():
    destinations = []

    async def resolve(host, port):
        destinations.append(host)
        return [PUBLIC] if host == "first.example" else [PUBLIC_V6]

    def request(call):
        if call.url.host == PUBLIC:
            return httpx.Response(307, headers={"location": "https://second.example/final"})
        assert call.url.host == PUBLIC_V6
        assert call.extensions["sni_hostname"] == "second.example"
        return httpx.Response(
            200, text="é" * 9_000, headers={"content-type": "text/plain; charset=utf-8"}
        )

    result = asyncio.run(
        Fetcher(resolve, httpx.MockTransport(request)).fetch("https://first.example/start")
    )
    assert destinations == ["first.example", "second.example"]
    assert result.url == "https://second.example/final"
    assert result.text == "é" * 8_000


def test_default_transport_keeps_certificate_checks_on_pinned_connection(monkeypatch):
    from httpcore._backends.auto import AutoBackend

    observed = []

    class Stream:
        async def start_tls(self, ssl_context, server_hostname, timeout):
            assert ssl_context.verify_mode == ssl.CERT_REQUIRED
            assert ssl_context.check_hostname is True
            observed.append(server_hostname)
            return self

        async def write(self, buffer, timeout=None):
            if buffer.startswith(b"GET "):
                assert b"Host: fixture.example\r\n" in buffer

        async def read(self, max_bytes, timeout=None):
            return b"HTTP/1.1 200 OK\r\nContent-Length: 5\r\n\r\nhello"

        async def aclose(self):
            pass

        def get_extra_info(self, info):
            return None

    async def connect(self, host, port, **kwargs):
        assert (host, port) == (PUBLIC, 443)
        return Stream()

    async def resolve(host, port):
        assert (host, port) == ("fixture.example", 443)
        return [PUBLIC]

    monkeypatch.setattr(AutoBackend, "connect_tcp", connect)
    assert asyncio.run(Fetcher(resolve).fetch("https://fixture.example/")).text == "hello"
    assert observed == ["fixture.example"]


def test_tavily_uses_shared_retry_and_replay_cache(tmp_path):
    calls = []
    waits = []
    tick = 0.0

    async def advance(delay):
        nonlocal tick
        waits.append(delay)
        tick += delay

    def request(call):
        assert call.url == httpx.URL("https://api.tavily.com/search")
        assert call.headers["Authorization"] == "Bearer synthetic-fixture"
        assert json.loads(call.content) == {
            "query": "cloud plans",
            "search_depth": "basic",
            "max_results": 5,
            "auto_parameters": False,
        }
        calls.append(call)
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "2"})
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "title": str(index),
                        "url": "https://fixture.example/",
                        "content": "Fictional content",
                    }
                    for index in range(6)
                ]
            },
        )

    layer = LiveCalls(
        tmp_path, {"tavily": 2}, monotonic=lambda: tick, sleep=advance, jitter=lambda: 0
    )
    live = TavilySearch(layer, SecretStr("synthetic-fixture"), httpx.MockTransport(request))
    replay = TavilySearch(
        LiveCalls(tmp_path, {}, mode="replay"), None, httpx.MockTransport(unexpected_request)
    )

    async def run():
        first = await live.search("cloud plans", run_index=1)
        assert len(first.results) == 5
        assert (await live.search("cloud plans", run_index=1)) == first
        assert (await replay.search("cloud plans", run_index=1)) == first
        with pytest.raises(ToolFailure, match="replay_cache_miss"):
            await replay.search("cloud plans", run_index=2)

    asyncio.run(run())
    assert len(calls) == 2
    assert waits == [2.0]
    assert "synthetic-fixture" not in next(tmp_path.glob("*.json")).read_text()
