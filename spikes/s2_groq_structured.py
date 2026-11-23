"""Request a Pydantic-shaped response and print Groq token usage."""

import json
from time import perf_counter

import httpx

from spikes._support import CAPITAL_PROMPT, GROQ_CHAT_URL, CapitalFact, require_env


def main() -> None:
    api_key = require_env("GROQ_API_KEY")
    model = require_env("GROQ_MODEL")
    started = perf_counter()
    try:
        response = httpx.post(
            GROQ_CHAT_URL,
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": model,
                "messages": [{"role": "user", "content": CAPITAL_PROMPT}],
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {
                        "name": "capital_fact",
                        "strict": True,
                        "schema": CapitalFact.model_json_schema(),
                    },
                },
                "temperature": 0,
            },
            timeout=20.0,
        )
        elapsed = perf_counter() - started
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise SystemExit(
            f"Groq returned HTTP {exc.response.status_code}. "
            "Check the key, strict structured-output model, and free-tier limits."
        ) from None
    except httpx.RequestError:
        raise SystemExit(
            "Could not reach Groq. Check the network and service availability."
        ) from None

    try:
        body = response.json()
        fact = CapitalFact.model_validate_json(body["choices"][0]["message"]["content"])
        usage = {
            name: body["usage"][name]
            for name in ("prompt_tokens", "completion_tokens", "total_tokens")
        }
    except (IndexError, KeyError, TypeError, ValueError):
        raise SystemExit(
            "Groq returned invalid structured output or missing token usage."
        ) from None
    if any(type(count) is not int for count in usage.values()):
        raise SystemExit("Groq returned invalid token counts.")
    print(
        json.dumps(
            {
                "model": model,
                "elapsed_s": round(elapsed, 3),
                "output": fact.model_dump(),
                "usage": usage,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
