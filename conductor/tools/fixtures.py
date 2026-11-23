"""Read-only search and page fixtures with deterministic lookup order."""

import hashlib
from pathlib import Path

from pydantic import ValidationError

from conductor.tools.fetch import validate_url
from conductor.tools.schemas import FetchOutput, NonBlank, SearchOutput, ToolFailure


class _SearchFixture(SearchOutput):
    match_any: list[NonBlank]


class Fixtures:
    def __init__(self, root: Path) -> None:
        self._root = root

    async def search(self, query: str, *, run_index: int = 0) -> SearchOutput:
        normalized = query.casefold()
        try:
            for path in sorted((self._root / "search").glob("*.json")):
                result = _SearchFixture.model_validate_json(path.read_bytes())
                if any(keyword.casefold() in normalized for keyword in result.match_any):
                    return SearchOutput(results=result.results)
        except (OSError, ValidationError):
            raise ToolFailure("invalid_fixture", "Search fixture could not be read.") from None
        return SearchOutput(results=[])

    async def fetch(self, url: str) -> FetchOutput:
        validate_url(url)
        key = hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]
        try:
            page = FetchOutput.model_validate_json(
                (self._root / "pages" / f"{key}.json").read_bytes()
            )
        except FileNotFoundError:
            raise ToolFailure("fixture_not_found", "No page fixture matches the URL.") from None
        except (OSError, ValidationError):
            raise ToolFailure("invalid_fixture", "Page fixture could not be read.") from None
        if page.url != url:
            raise ToolFailure("invalid_fixture", "Page fixture URL does not match the request.")
        return page
