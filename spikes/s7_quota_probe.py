"""Sample a few increasing request rates within an operator-supplied RPM cap."""

import argparse
import json
import os
import re
from time import perf_counter, sleep

import httpx

from spikes._support import GROQ_CHAT_URL, SEARCH_QUERY, TAVILY_SEARCH_URL, require_env

KEYS = {"gemini": "GEMINI_API_KEY", "groq": "GROQ_API_KEY", "tavily": "TAVILY_API_KEY"}


def build_request(provider: str) -> httpx.Request:
    key = require_env(KEYS[provider])
    if provider == "gemini":
        model = require_env("GEMINI_MODEL").removeprefix("models/")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", model):
            raise SystemExit("GEMINI_MODEL must contain a model ID from Google AI Studio.")
        return httpx.Request(
            "POST",
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            headers={"x-goog-api-key": key},
            json={
                "contents": [{"parts": [{"text": "Reply with OK."}]}],
                "generationConfig": {"maxOutputTokens": 32},
            },
        )
    headers = {"Authorization": f"Bearer {key}"}
    if provider == "groq":
        return httpx.Request(
            "POST",
            GROQ_CHAT_URL,
            headers=headers,
            json={
                "model": require_env("GROQ_MODEL"),
                "messages": [{"role": "user", "content": "Reply with OK."}],
                "max_completion_tokens": 32,
            },
        )
    return httpx.Request(
        "POST",
        TAVILY_SEARCH_URL,
        headers=headers,
        json={
            "query": SEARCH_QUERY,
            "search_depth": "basic",
            "auto_parameters": False,
            "max_results": 1,
        },
    )


def rate_limit_headers(headers: httpx.Headers) -> dict[str, str]:
    return {
        name: value
        for name, value in headers.items()
        if name == "retry-after" or name.removeprefix("x-").startswith(("ratelimit", "rate-limit"))
    }


def probe(client: httpx.Client, provider: str, request: httpx.Request, max_rpm: int) -> bool:
    started = perf_counter()
    last_sent = None
    headroom = None
    accepted = 0
    rates = (max_rpm / 4, max_rpm / 2, float(max_rpm))
    schedule = [(target, sample) for target in rates for sample in (1, 2)]
    for target, sample in schedule:
        if last_sent is not None:
            sleep(max(0.0, last_sent + 60 / target - perf_counter()))
        sent = perf_counter()
        try:
            response = client.send(request)
        except httpx.RequestError:
            raise SystemExit(
                f"Could not reach {provider}. Check the network and service."
            ) from None
        print(
            json.dumps(
                {
                    "provider": provider,
                    "target_rpm": target,
                    "sample": sample,
                    "status": response.status_code,
                    "latency_s": round(perf_counter() - sent, 3),
                    "rate_limit_headers": rate_limit_headers(response.headers),
                }
            ),
            flush=True,
        )
        if response.status_code == 429:
            break
        if not response.is_success:
            raise SystemExit(
                f"{provider} returned HTTP {response.status_code}. Check the key, model, and free-tier limits."
            )
        accepted += 1
        if sample == 2 and last_sent is not None:
            headroom = max(headroom or 0.0, 60 / (sent - last_sent))
        last_sent = sent

    completed = accepted == len(schedule)
    print(
        json.dumps(
            {
                "provider": provider,
                "accepted_requests": accepted,
                "highest_accepted_sample_rpm": round(headroom, 2) if headroom is not None else None,
                "stopped_on_429": not completed,
                "elapsed_s": round(perf_counter() - started, 3),
            }
        ),
        flush=True,
    )
    return completed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live", action="store_true", help="Allow up to six requests per provider."
    )
    parser.add_argument("--provider", choices=("all", *KEYS), required=True)
    parser.add_argument(
        "--max-rpm", type=int, required=True, help="Cap from your free-tier dashboard."
    )
    args = parser.parse_args()
    if not args.live:
        parser.error("This manual spike requires --live to send requests.")
    if args.max_rpm < 1:
        parser.error("--max-rpm must be at least 1.")

    providers = [args.provider]
    if args.provider == "all":
        providers = [name for name, key in KEYS.items() if os.getenv(key, "").strip()]
        if not providers:
            parser.error("Set at least one of GEMINI_API_KEY, GROQ_API_KEY, or TAVILY_API_KEY.")
        for provider, key in KEYS.items():
            if provider not in providers:
                print(f"Skipping {provider} because {key} is missing.", flush=True)
    requests = [(provider, build_request(provider)) for provider in providers]
    with httpx.Client(timeout=20.0) as client:
        for provider, request in requests:
            if not probe(client, provider, request, args.max_rpm):
                return


if __name__ == "__main__":
    main()
