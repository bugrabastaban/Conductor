"""Compare embeddings of the same ten English sentences on Gemini and locally."""

import argparse
import json
import math
from time import perf_counter

import httpx
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction
from google import genai
from google.genai import errors, types

from spikes._support import require_env

SENTENCES = [
    "A kitten slept on a sunny windowsill.",
    "A young cat napped by a warm window.",
    "The train departs at six in the morning.",
    "A gardener planted tomatoes beside the fence.",
    "The library lends books and audiobooks.",
    "Heavy rain delayed the football match.",
    "The bakery sold its last loaf at noon.",
    "A new battery restored power to the radio.",
    "The hikers filled their bottles at the spring.",
    "Three musicians rehearsed in the empty hall.",
]


def cosine(left: list[float], right: list[float]) -> float:
    denominator = math.hypot(*left) * math.hypot(*right)
    if not math.isfinite(denominator) or denominator == 0:
        raise SystemExit("The embedding model returned a zero-length or non-finite vector.")
    return math.fsum(a * b for a, b in zip(left, right, strict=True)) / denominator


def report(model: str, vectors: list[list[float]], elapsed: float) -> None:
    dimensions = {len(vector) for vector in vectors}
    if len(vectors) != len(SENTENCES) or len(dimensions) != 1 or 0 in dimensions:
        raise SystemExit(f"{model} did not return ten non-empty vectors of one dimension.")
    related = cosine(vectors[0], vectors[1])
    unrelated = cosine(vectors[0], vectors[2])
    print(
        json.dumps(
            {
                "model": model,
                "sentences": len(vectors),
                "dimensions": len(vectors[0]),
                "elapsed_s": round(elapsed, 3),
                "related_cosine": round(related, 4),
                "unrelated_cosine": round(unrelated, 4),
                "related_pair_ranks_higher": related > unrelated,
            },
            indent=2,
        )
    )


def gemini_embeddings() -> None:
    api_key = require_env("GEMINI_API_KEY")
    model = require_env("GEMINI_EMBEDDING_MODEL")
    contents = [types.Content(parts=[types.Part(text=sentence)]) for sentence in SENTENCES]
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
            response = client.models.embed_content(model=model, contents=contents)
    except errors.APIError as exc:
        raise SystemExit(
            f"Gemini embeddings returned HTTP {exc.code}. Check the key, model, and free-tier limits."
        ) from None
    except httpx.RequestError:
        raise SystemExit(
            "Could not reach Gemini embeddings. Check the network and service."
        ) from None
    vectors = [embedding.values or [] for embedding in response.embeddings or []]
    report(model, vectors, perf_counter() - started)


def local_embeddings() -> None:
    started = perf_counter()
    try:
        vectors = DefaultEmbeddingFunction()(SENTENCES)
    except (ImportError, OSError, ValueError, httpx.HTTPError):
        raise SystemExit(
            "Could not load Chroma's local embedding model. Run make setup and "
            "check network access for the initial model download."
        ) from None
    report(
        "all-MiniLM-L6-v2 (local)",
        [vector.tolist() for vector in vectors],
        perf_counter() - started,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--option", choices=("both", "gemini", "local"), default="both")
    args = parser.parse_args()
    if args.option in ("both", "gemini"):
        gemini_embeddings()
    if args.option in ("both", "local"):
        local_embeddings()


if __name__ == "__main__":
    main()
