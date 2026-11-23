# T01 verification

Run these commands from the repository root.

## Start the local stack

```sh
make up
curl localhost:8000/health
make down
```

The response is `{"status":"ok"}` after the backend connects to Postgres and
creates its three tables. On Windows PowerShell, use `curl.exe` if `curl` is
aliased. `make down` keeps the database volume.

For backend development on the host, run `make setup`,
`docker compose up -d --wait postgres`, then `make run-backend`.
The Postgres port defaults to 5432 and can be set with `POSTGRES_PORT` if
another local database already listens there. Use the same port in both
commands, for example by setting it in the root `.env`.
The database uses the `conductor` role, database and local development
password by default. Set `POSTGRES_PASSWORD` before starting with a new
database volume to use a different password.

## Manual structured call and cache hit

Set `GEMINI_API_KEY` in the root `.env` for the default model. To use the
Groq alternative, set `LLM_PROVIDER=groq` and `GROQ_API_KEY` instead.
Use a free-tier credential and the configured T00 model. Run
`uv run --locked python`, then paste the following into the Python
interpreter. It prints only the two cache flags and uses a fresh temporary
directory under the configured cache path for this check.

```python
exec("""
import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

from pydantic import BaseModel

from conductor.config.providers import make_live_calls, make_llm_provider
from conductor.config.settings import Settings
from conductor.llm.base import LLMRequest, Message


class DemoResponse(BaseModel):
    answer: str


async def verify():
    settings = Settings(eval_mode="live")
    settings.cache_dir.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="t01-manual-", dir=settings.cache_dir) as directory:
        settings.cache_dir = Path(directory)
        calls = make_live_calls(settings)
        request = LLMRequest(
            model=settings.llm_model,
            messages=[Message(role="user", content="Return the word hello in the answer field.")],
            response_schema=DemoResponse,
        )
        first = await calls.generate(settings.llm_provider, request, lambda: make_llm_provider(settings))
        second = await calls.generate(settings.llm_provider, request, lambda: make_llm_provider(settings))
        assert not first.cached and second.cached
        assert DemoResponse.model_validate_json(first.text) == DemoResponse.model_validate_json(second.text)
        print(f"first cached={first.cached}, second cached={second.cached}")


asyncio.run(verify())
""")
```

Expected output is `first cached=False, second cached=True`.

The prices in `conductor/config/pricing.json` are standard notional USD per
million tokens, even when a run uses the free tier.
[Gemini 3.5 Flash-Lite pricing](https://aistudio.google.com/docs/pricing#gemini-3.5-flash-lite)
[Groq GPT OSS 120B pricing](https://console.groq.com/docs/model/openai/gpt-oss-120b)
