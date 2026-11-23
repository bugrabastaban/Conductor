"""Request a Pydantic-shaped response and print Gemini token usage."""

import json
from time import perf_counter

import httpx
from google import genai
from google.genai import errors, types
from pydantic import ValidationError

from spikes._support import CAPITAL_PROMPT, CapitalFact, require_env


def main() -> None:
    api_key = require_env("GEMINI_API_KEY")
    model = require_env("GEMINI_MODEL")
    started = perf_counter()
    try:
        with (
            httpx.Client() as transport,
            genai.Client(
                enterprise=False,
                api_key=api_key,
                http_options=types.HttpOptions(
                    httpx_client=transport,
                    timeout=20_000,
                    retry_options=types.HttpRetryOptions(attempts=1),
                ),
            ) as client,
        ):
            response = client.models.generate_content(
                model=model,
                contents=CAPITAL_PROMPT,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_json_schema=CapitalFact.model_json_schema(),
                    temperature=0,
                ),
            )
        elapsed = perf_counter() - started
        fact = CapitalFact.model_validate_json(response.text or "")
    except errors.APIError as exc:
        raise SystemExit(
            f"Gemini returned HTTP {exc.code}. Check the key, model, and free-tier limits."
        ) from None
    except httpx.RequestError:
        raise SystemExit(
            "Could not reach Gemini. Check the network and service availability."
        ) from None
    except ValidationError:
        raise SystemExit("Gemini returned no valid JSON matching the requested schema.") from None

    if response.usage_metadata is None:
        raise SystemExit("Gemini returned no token usage metadata.")
    print(
        json.dumps(
            {
                "model": model,
                "elapsed_s": round(elapsed, 3),
                "output": fact.model_dump(),
                "usage": response.usage_metadata.model_dump(mode="json", exclude_none=True),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
