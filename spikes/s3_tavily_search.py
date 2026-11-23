"""Make one basic Tavily search and print the result previews and latency."""

import json
import re
from time import perf_counter
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel

from spikes._support import SEARCH_QUERY, TAVILY_SEARCH_URL, require_env

EMAIL = re.compile(r"([\w.+-])[\w.+-]*@([\w.-]+\.[A-Za-z]{2,})")


class SearchResult(BaseModel):
    title: str
    url: str
    content: str


class SearchResponse(BaseModel):
    results: list[SearchResult]


def preview(result: SearchResult, api_key: str) -> dict[str, str]:
    url = urlsplit(result.url)
    public_url = url._replace(netloc=url.netloc.rsplit("@", 1)[-1], query="", fragment="").geturl()
    fields = {"title": result.title, "url": public_url, "snippet": result.content}
    return {
        name: EMAIL.sub(r"\1***@\2", value.replace(api_key, "***"))[:300]
        for name, value in fields.items()
    }


def main() -> None:
    api_key = require_env("TAVILY_API_KEY")
    started = perf_counter()
    try:
        response = httpx.post(
            TAVILY_SEARCH_URL,
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "query": SEARCH_QUERY,
                "search_depth": "basic",
                "auto_parameters": False,
                "max_results": 3,
            },
            timeout=20.0,
        )
        elapsed = perf_counter() - started
        response.raise_for_status()
        result = SearchResponse.model_validate_json(response.content)
        results = [preview(item, api_key) for item in result.results[:3]]
    except httpx.HTTPStatusError as exc:
        raise SystemExit(
            f"Tavily returned HTTP {exc.response.status_code}. Check the key and free-tier limits."
        ) from None
    except httpx.RequestError:
        raise SystemExit(
            "Could not reach Tavily. Check the network and service availability."
        ) from None
    except ValueError:
        raise SystemExit("Tavily returned an invalid search result.") from None

    print(
        json.dumps(
            {"query": SEARCH_QUERY, "elapsed_s": round(elapsed, 3), "results": results}, indent=2
        )
    )


if __name__ == "__main__":
    main()
