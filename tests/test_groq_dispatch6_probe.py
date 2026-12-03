import asyncio
import json
import sqlite3
import sys
from hashlib import sha256

import httpx
import pytest

from conductor.agents.specialists import Decision
from conductor.llm.base import LLMRequest, Message, ProviderError
from conductor.llm.groq import GroqProvider
from conductor.llm.live import _identity, cache_key
from eval import probe_groq_dispatch6 as probe
from eval.comparison_quota import estimate_reservation

SECRET = "gsk_mock-secret-do-not-persist"
PROMPT = "unmasked-offline-prompt"
GENERATION = "unmasked-offline-generation"
REVISION = "a" * 40


@pytest.fixture
def verified_request(monkeypatch):
    request = LLMRequest(
        model=probe.MODEL,
        messages=[Message(role="system", content=PROMPT), Message(role="user", content="Revise.")],
        response_schema=Decision,
    )

    def capture(outbound):
        monkeypatch.setattr(probe, "BODY_BYTES", len(outbound.content))
        monkeypatch.setattr(probe, "BODY_SHA256", sha256(outbound.content).hexdigest())
        return httpx.Response(400)

    with pytest.raises(ProviderError):
        asyncio.run(GroqProvider(SECRET, httpx.MockTransport(capture)).generate(request))
    monkeypatch.setattr(probe, "REQUEST_KEY", cache_key(probe.PROVIDER, request))
    monkeypatch.setattr(probe, "RESERVATION", estimate_reservation(_identity(request)))
    return request


@pytest.fixture
def storage(tmp_path, monkeypatch):
    def private_root():
        return tmp_path

    monkeypatch.setattr(probe, "private_temp_root", private_root)
    evidence = tmp_path / "evidence"
    evidence.mkdir()
    (evidence / "archive").write_bytes(b"read-only fixture evidence")
    return evidence, tmp_path / (probe.OUTPUT_PREFIX + "fixture")


def test_dry_run_only_uses_offline_http_transport(verified_request, storage, monkeypatch, capsys):
    evidence, output = storage
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setattr(
        httpx, "AsyncHTTPTransport", lambda **_: pytest.fail("Real transport constructed")
    )
    monkeypatch.setattr(probe, "reconstruct", lambda path: verified_request)
    monkeypatch.setattr(probe, "execution_revision", lambda _: REVISION)
    monkeypatch.setattr(
        sys, "argv", ["probe", "--evidence", str(evidence), "--revision", REVISION, "--dry-run"]
    )
    probe.main()
    result = json.loads(capsys.readouterr().out)
    assert result == {**probe.manifest(REVISION), "mode": "dry_run", "dispatch_count": 0}
    assert not output.exists()
    assert (evidence / "archive").read_bytes() == b"read-only fixture evidence"


@pytest.mark.parametrize(
    "case,status,category,outcome,usage",
    [
        ("ok", 200, None, "response", (19, 3)),
        ("known", 400, "structured_output_rejected", "http_error", (None, None)),
        ("unknown", 400, "unclassified_http_error", "http_error", (None, None)),
        ("redirect", 307, "unclassified_http_error", "http_error", (None, None)),
        ("throttle", 429, "unclassified_http_error", "http_error", (None, None)),
        ("unavailable", 503, "unclassified_http_error", "http_error", (None, None)),
        ("transport", None, None, "transport_error", (None, None)),
        ("invalid", 200, None, "invalid_structured_output", (19, 3)),
    ],
)
def test_live_path_dispatches_at_most_once_and_persists_only_safe_metadata(
    verified_request, storage, caplog, case, status, category, outcome, usage
):
    evidence, output = storage
    requests = []

    def respond(request):
        requests.append(request)
        assert sha256(request.content).hexdigest() == probe.BODY_SHA256
        assert request.headers["authorization"] == f"Bearer {SECRET}"
        if case == "transport":
            raise httpx.ConnectError(GENERATION, request=request)
        if status == 200:
            decision = (
                {"missing_prerequisite": "Fixture", "reason": GENERATION}
                if case == "ok"
                else {"wrong_key": GENERATION}
            )
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "finish_reason": "stop",
                            "message": {"content": json.dumps({"decision": decision})},
                        }
                    ],
                    "usage": {"prompt_tokens": 19, "completion_tokens": 3},
                },
            )
        return httpx.Response(
            status,
            headers={"Location": "https://example.test/" + GENERATION, "Retry-After": "1"},
            json={
                "error": {
                    "code": "json_validate_failed" if case == "known" else SECRET,
                    "message": f"{SECRET} {PROMPT}",
                    "failed_generation": GENERATION,
                }
            },
        )

    path = asyncio.run(
        probe.probe_once(
            verified_request,
            revision=REVISION,
            evidence=evidence,
            output=output,
            allowance=6000,
            api_key=SECRET,
            transport_factory=lambda: httpx.MockTransport(respond),
            clock=lambda: 10.0,
        )
    )
    assert len(requests) == 1 and path == output / "report.json"
    assert list(output.iterdir()) == [path]
    assert json.loads(path.read_bytes()) == {
        **probe.manifest(REVISION),
        "mode": "live",
        "confirmed_token_allowance": 6000,
        "dispatch_count": 1,
        "http_status": status,
        "outcome": outcome,
        "error_category": category,
        "tokens_in": usage[0],
        "tokens_out": usage[1],
        "elapsed_seconds": 0.0,
    }
    for sentinel in (SECRET, PROMPT, GENERATION, "failed_generation", "authorization"):
        assert sentinel not in path.read_text("utf-8") + caplog.text
    assert (evidence / "archive").read_bytes() == b"read-only fixture evidence"


@pytest.mark.parametrize(
    "failure,reason",
    [
        ("request_key", "request identity"),
        ("body_sha256", "outbound HTTP body"),
        ("allowance", "token allowance"),
        ("existing", "directory already exists"),
        ("outside", "user temporary directory"),
    ],
)
def test_preflight_refuses_before_constructing_upstream_transport(
    verified_request, storage, monkeypatch, failure, reason
):
    evidence, output = storage
    allowance = 6000
    if failure == "request_key":
        monkeypatch.setattr(probe, "REQUEST_KEY", "0" * 64)
    elif failure == "body_sha256":
        monkeypatch.setattr(probe, "BODY_SHA256", "0" * 64)
    elif failure == "allowance":
        allowance = probe.RESERVATION - 1
    elif failure == "existing":
        output.mkdir()
        (output / "report.json").write_bytes(b"previous evidence")
    else:
        output = evidence / output.name
    with pytest.raises(probe.ProbeRefused, match=reason):
        asyncio.run(
            probe.probe_once(
                verified_request,
                revision=REVISION,
                evidence=evidence,
                output=output,
                allowance=allowance,
                api_key=SECRET,
                transport_factory=lambda: pytest.fail("Upstream transport constructed"),
            )
        )
    if failure == "existing":
        assert (output / "report.json").read_bytes() == b"previous evidence"
    else:
        assert not output.exists()


def test_transport_rechecks_body_and_blocks_reuse_after_connection_failure(monkeypatch):
    payload = b'{"fixture":"verified"}'
    monkeypatch.setattr(probe, "BODY_BYTES", len(payload))
    monkeypatch.setattr(probe, "BODY_SHA256", sha256(payload).hexdigest())
    sent = []

    def fail_connect(request):
        sent.append(request)
        raise httpx.ConnectError("Offline simulated failure", request=request)

    guard = probe.SingleDispatch(httpx.MockTransport(fail_connect))
    request = httpx.Request("POST", probe.ENDPOINT, content=payload)

    async def verify():
        with pytest.raises(probe.ProbeRefused, match="outbound HTTP body"):
            await guard.handle_async_request(
                httpx.Request("POST", probe.ENDPOINT, content=b"drift")
            )
        assert not sent
        with pytest.raises(httpx.ConnectError):
            await guard.handle_async_request(request)
        with pytest.raises(probe.ProbeRefused, match="already used"):
            await guard.handle_async_request(request)

    asyncio.run(verify())
    assert len(sent) == guard.count == 1


def test_cli_requires_explicit_live_mode_and_confirmed_allowance(monkeypatch):
    common = ["probe", "--evidence", "evidence", "--revision", REVISION]
    for mode in (
        [],
        ["--live", "--output", "out"],
        ["--live", "--confirmed-token-allowance", "6000"],
    ):
        monkeypatch.setattr(sys, "argv", common + mode)
        with pytest.raises(SystemExit) as error:
            probe.main()
        assert error.value.code == 2


def test_historical_snapshot_verifies_bytes_before_access(tmp_path):
    path = tmp_path / "evidence.sqlite"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE evidence (value TEXT)")
        db.execute("INSERT INTO evidence VALUES ('fixture')")
    original = path.read_bytes()
    assert probe.read_snapshot(path, sha256(original).hexdigest()) == original
    with pytest.raises(probe.ProbeRefused, match="input hash differs"):
        probe.read_snapshot(path, "0" * 64)
    assert path.read_bytes() == original
