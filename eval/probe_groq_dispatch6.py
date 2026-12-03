"""Isolated, one-request diagnostic for the interrupted T12-B Groq dispatch."""

import argparse
import asyncio
import json
import os
import sqlite3
import subprocess
import time
from collections.abc import Callable
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory, gettempdir
from typing import Any

import httpx

from conductor.agents.specialists import Decision, Finish
from conductor.llm.base import (
    LLMRequest,
    LLMResponse,
    Message,
    ProviderError,
    StructuredOutputError,
    TokenUsage,
)
from conductor.llm.groq import GroqProvider
from conductor.llm.live import LiveCalls, RetryExhausted, _identity, cache_key
from conductor.schemas import Review
from eval.comparison_quota import WindowQuota, estimate_reservation

HISTORICAL_REVISION = "9d0d3ebf301b9a4dda0e654c46872f166ed45c23"
REQUEST_KEY = "ff0d99509b5a2fe66a588ecf6351ac0f53a3f5251a1e71a4df72cb763f97a937"
BODY_SHA256 = "0bab5da5465c86375ea3775d4f2704146913d451ca6ff871e4170c904b6f49e9"
BODY_BYTES = 5760
RESERVATION = 2955
PROVIDER = "groq"
MODEL = "openai/gpt-oss-120b"
ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"
OUTPUT_PREFIX = "conductor-groq-dispatch6-"
CELL = Path("cells/B/tasks/0/research_summary-001")
CANDIDATE = CELL / "cache/08ed45b114fe1dd261817e0e525ab746274b59cc81bf5decd3ffd5e3a3268d18.json"


class ProbeRefused(RuntimeError):
    """A failed diagnostic precondition with a safe operator message."""


def read_snapshot(path: Path, digest: str) -> bytes:
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ProbeRefused("Historical input hash differs")
    return data


def reconstruct(evidence: Path) -> LLMRequest:
    journal = read_snapshot(
        evidence / "journal.sqlite",
        "5c391ed54b27c54101d0215dae614765fe2975d9461d07c466f0f00ea3c4c5a5",
    )
    trace = read_snapshot(
        evidence / CELL / "state/tasks.sqlite",
        "9d9704ecab113f53532807f0371622a719ee65d5e3adc4c65151724101c6c69c",
    )
    cached = read_snapshot(
        evidence / CANDIDATE,
        "55c6e62ee5f4c14d3db281251ac4383401096b3df73b36fe882c7f79ff68facd",
    )
    with closing(sqlite3.connect(":memory:")) as db:
        db.deserialize(journal)
        db.execute("PRAGMA query_only=ON")
        campaign = json.loads(db.execute("SELECT data FROM identity").fetchone()[0])
    if campaign["git"] != HISTORICAL_REVISION or campaign["configurations"]["B"]["agent"] != [
        PROVIDER,
        MODEL,
    ]:
        raise ProbeRefused("Historical campaign identity differs")
    with closing(sqlite3.connect(":memory:")) as db:
        db.deserialize(trace)
        db.execute("PRAGMA query_only=ON")
        events = {
            seq: (name, status, json.loads(inp), json.loads(out))
            for seq, name, status, inp, out in db.execute(
                "SELECT seq, name, status, input, output FROM trace_events "
                "WHERE seq IN (17, 18, 20, 27)"
            )
        }
    system, user = (Message.model_validate(m) for m in events[17][2]["messages"])
    candidate = Decision.model_validate_json(LLMResponse.model_validate_json(cached).text).decision
    review = Review.model_validate(events[27][3])
    if not isinstance(candidate, Finish) or review.verdict != "reject" or not review.feedback:
        raise ProbeRefused("Historical candidate or review state differs")
    # The trace preserves the job fields and order. Substitute the persisted revision inputs.
    prefix, content = user.content.split("\n", 1)
    job = json.loads(content)
    job.update(
        attempt=2,
        review_cycles=1,
        feedback=review.feedback[:2000],
        previous_output=candidate.output[:4000],
        prior_evidence=[
            {
                "tool": name,
                "status": status,
                "input": inp,
                "output": out,
                "attempt": 1,
                "subtask": "s1",
            }
            for name, status, inp, out in (events[18], events[20])
        ],
    )
    content = json.dumps(job, ensure_ascii=False, separators=(",", ":"))
    return LLMRequest(
        model=MODEL,
        temperature=0,
        run_index=0,
        response_schema=Decision,
        messages=[system, Message(role="user", content=f"{prefix}\n{content}")],
    )


def verify_request(request: LLMRequest) -> None:
    if (
        request.model != MODEL
        or request.temperature != 0
        or request.run_index != 0
        or request.response_schema is not Decision
        or request.tools
        or [m.role for m in request.messages] != ["system", "user"]
        or cache_key(PROVIDER, request) != REQUEST_KEY
        or estimate_reservation(_identity(request)) != RESERVATION
    ):
        raise ProbeRefused("Reconstructed request identity differs")


class SingleDispatch(httpx.AsyncBaseTransport):
    def __init__(self, transport: httpx.AsyncBaseTransport) -> None:
        self.transport = transport
        self.count = 0
        self.status: int | None = None

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if self.count:
            raise ProbeRefused("Single dispatch already used")
        if (
            request.method != "POST"
            or str(request.url) != ENDPOINT
            or len(request.content) != BODY_BYTES
            or sha256(request.content).hexdigest() != BODY_SHA256
        ):
            raise ProbeRefused("Reconstructed outbound HTTP body or endpoint differs")
        self.count += 1
        response = await self.transport.handle_async_request(request)
        self.status = response.status_code
        return response

    async def aclose(self) -> None:
        await self.transport.aclose()


async def verify_envelope(request: LLMRequest) -> None:
    verify_request(request)
    # The real adapter serializes the request into a mock sink. No real transport is constructed.
    mock = httpx.MockTransport(lambda _: httpx.Response(400))
    guard = SingleDispatch(mock)
    try:
        await GroqProvider("offline-placeholder", guard).generate(request)
    except ProviderError as error:
        if error.status == 400 and guard.count == 1:
            return
    raise ProbeRefused("Offline envelope check failed")


def execution_revision(expected: str) -> str:
    root = Path(__file__).resolve().parent.parent

    def git(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", "-C", str(root), *args], capture_output=True, text=True, check=False
        )

    commit = git("rev-parse", "HEAD")
    status = git("status", "--porcelain", "--untracked-files=all")
    if (
        commit.returncode
        or commit.stdout.strip() != expected
        or git("symbolic-ref", "--quiet", "HEAD").returncode != 1
        or status.returncode
        or status.stdout
        or (root / ".env").exists()
    ):
        raise ProbeRefused("Use a clean detached checkout of the approved execution revision")
    return expected


def private_temp_root() -> Path:
    if os.name == "nt":
        return (Path(os.environ["LOCALAPPDATA"]) / "Temp").resolve(strict=True)
    return Path(gettempdir()).resolve(strict=True)


def create_output(output: Path, evidence: Path) -> Path:
    root = private_temp_root()
    if output.parent.resolve() != root or not output.name.startswith(OUTPUT_PREFIX):
        raise ProbeRefused("Choose a fresh diagnostic directory under the user temporary directory")
    directory = root / output.name
    source = evidence.resolve()
    if directory.is_relative_to(source) or source.is_relative_to(directory):
        raise ProbeRefused("Diagnostic output overlaps historical evidence")
    try:
        directory.mkdir(mode=0o700)
    except FileExistsError:
        raise ProbeRefused("Diagnostic output directory already exists") from None
    return directory


def manifest(revision: str) -> dict[str, Any]:
    return {
        "revision": revision,
        "historical_revision": HISTORICAL_REVISION,
        "provider": PROVIDER,
        "model": MODEL,
        "temperature": 0,
        "schema": Decision.__name__,
        "run_index": 0,
        "request_key": REQUEST_KEY,
        "body_bytes": BODY_BYTES,
        "body_sha256": BODY_SHA256,
        "reserved_tokens": RESERVATION,
    }


async def probe_once(
    request: LLMRequest,
    *,
    revision: str,
    evidence: Path,
    output: Path,
    allowance: int,
    api_key: str,
    transport_factory: Callable[[], httpx.AsyncBaseTransport],
    clock: Callable[[], float] = time.monotonic,
) -> Path:
    await verify_envelope(request)
    if allowance < RESERVATION:
        raise ProbeRefused("Confirmed token allowance is below the verified local reservation")
    if not api_key:
        raise ProbeRefused("The Groq API credential is required")
    directory = create_output(output, evidence)
    guard = SingleDispatch(transport_factory())
    quota = WindowQuota(
        {PROVIDER: 1}, {PROVIDER: 6000}, {PROVIDER: allowance}, clock=clock, record=lambda _: None
    )
    adapter = GroqProvider(api_key, guard)
    category: str | None = None

    def observe_http_error(_attempt: int, error: ProviderError, _latency: int) -> None:
        nonlocal category
        category = error.category.value if error.category is not None else None

    async def generate_usage() -> TokenUsage:
        response = await adapter.generate(request)
        return TokenUsage(tokens_in=response.tokens_in, tokens_out=response.tokens_out)

    usage = None
    start = clock()
    with TemporaryDirectory(dir=directory) as cache:
        calls = LiveCalls(
            Path(cache), {PROVIDER: 3}, max_attempts=1, max_wait=0, monotonic=clock, admission=quota
        )
        try:
            usage = await calls.call(
                PROVIDER,
                _identity(request),
                generate_usage,
                TokenUsage,
                on_http_error=observe_http_error,
            )
        except (ProviderError, RetryExhausted):
            outcome = "http_error"
        except StructuredOutputError as error:
            outcome, usage = "invalid_structured_output", error.usage
        except ProbeRefused:
            raise
        except (RuntimeError, ValueError):
            outcome = "transport_error" if guard.status is None else "invalid_provider_response"
        else:
            outcome = "response"
    if guard.count != 1:
        raise ProbeRefused("Diagnostic stopped before upstream dispatch")
    path = directory / "report.json"
    with path.open("x", encoding="utf-8") as file:
        json.dump(
            {
                **manifest(revision),
                "mode": "live",
                "confirmed_token_allowance": allowance,
                "dispatch_count": guard.count,
                "http_status": guard.status,
                "outcome": outcome,
                "error_category": category,
                "tokens_in": usage.tokens_in if usage else None,
                "tokens_out": usage.tokens_out if usage else None,
                "elapsed_seconds": round(max(0.0, clock() - start), 6),
            },
            file,
            indent=2,
        )
        file.write("\n")
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, required=True, help="Read-only campaign backup")
    parser.add_argument("--revision", required=True, help="Pinned diagnostic execution commit")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--live", action="store_true")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--confirmed-token-allowance", type=int)
    args = parser.parse_args()
    if args.live and (args.output is None or args.confirmed_token_allowance is None):
        parser.error("--live requires --output and --confirmed-token-allowance")
    if args.dry_run and (args.output is not None or args.confirmed_token_allowance is not None):
        parser.error("--dry-run only reads the evidence")
    try:
        revision = execution_revision(args.revision)
        request = reconstruct(args.evidence)
        if args.dry_run:
            asyncio.run(verify_envelope(request))
            print(
                json.dumps({**manifest(revision), "mode": "dry_run", "dispatch_count": 0}, indent=2)
            )
            return
        report = asyncio.run(
            probe_once(
                request,
                revision=revision,
                evidence=args.evidence,
                output=args.output,
                allowance=args.confirmed_token_allowance,
                api_key=os.environ.get("GROQ_API_KEY", ""),
                transport_factory=lambda: httpx.AsyncHTTPTransport(retries=0, trust_env=False),
            )
        )
        print(report)
    except ProbeRefused as error:
        parser.exit(2, f"Diagnostic refused: {error}\n")
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
        parser.exit(2, "Diagnostic refused: unable to read verified evidence or write the report\n")


if __name__ == "__main__":
    main()
