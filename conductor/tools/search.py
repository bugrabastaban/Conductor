"""Search provider boundary with Tavily behind the shared live-call layer."""

from typing import Protocol

import httpx
from pydantic import SecretStr, ValidationError

from conductor.llm.base import CallResult, ProviderError
from conductor.llm.live import LiveCalls, ReplayMiss, RetryExhausted
from conductor.tools.schemas import SearchHit, SearchOutput, ToolFailure


class SearchProvider(Protocol):
    async def search(self, query: str, *, run_index: int = 0) -> SearchOutput: ...


class _SearchResponse(CallResult):
    results: SearchOutput


class TavilySearch:
    def __init__(
        self,
        calls: LiveCalls,
        key: SecretStr | None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._calls = calls
        self._key = key
        self._transport = transport

    async def search(self, query: str, *, run_index: int = 0) -> SearchOutput:
        async def invoke() -> _SearchResponse:
            if self._key is None:
                raise ToolFailure("search_not_configured", "Set TAVILY_API_KEY for live search.")
            async with httpx.AsyncClient(
                transport=self._transport, trust_env=False, timeout=15
            ) as client:
                response = await client.post(
                    "https://api.tavily.com/search",
                    headers={"Authorization": f"Bearer {self._key.get_secret_value()}"},
                    json={
                        "query": query,
                        "max_results": 5,
                        "search_depth": "basic",
                        "auto_parameters": False,
                    },
                )
            if not response.is_success:
                raise ProviderError(response.status_code, response.headers.get("retry-after"))
            try:
                hits = response.json()["results"]
                if not isinstance(hits, list):
                    raise ValueError
                results = [
                    SearchHit.model_validate(
                        {"title": hit["title"], "url": hit["url"], "snippet": hit["content"]}
                    )
                    for hit in hits[:5]
                ]
                return _SearchResponse(results=SearchOutput(results=results))
            except (KeyError, TypeError, ValueError, ValidationError):
                raise ToolFailure(
                    "invalid_search_output", "Search provider returned an invalid result."
                ) from None

        identity = {
            "model": "basic",
            "messages": [{"role": "user", "content": query}],
            "tools": [],
            "temperature": 0.0,
            "run_index": run_index,
            "max_results": 5,
        }
        try:
            return (await self._calls.call("tavily", identity, invoke, _SearchResponse)).results
        except ReplayMiss:
            raise ToolFailure("replay_cache_miss", "Replay has no cached search result.") from None
        except RetryExhausted:
            raise ToolFailure(
                "search_retry_exhausted", "Search retry budget was exhausted.", retryable=True
            ) from None
        except ProviderError:
            raise ToolFailure(
                "search_http_error", "Search provider rejected the request."
            ) from None
        except httpx.TimeoutException:
            raise TimeoutError from None
        except httpx.HTTPError:
            raise ToolFailure(
                "search_failed", "Search provider could not be reached.", retryable=True
            ) from None
        except ValueError:
            if "tavily" not in self._calls.rpm and self._calls.mode == "live":
                raise ToolFailure(
                    "search_not_configured", "Set TAVILY_RPM for uncached live search."
                ) from None
            raise ToolFailure(
                "invalid_search_output", "Search cache entry could not be read."
            ) from None
