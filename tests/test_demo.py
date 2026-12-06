import json

import httpx
import pytest

from conductor.demo import GOAL, follow


@pytest.mark.parametrize("terminal,code", [("completed", 0), ("failed", 1), ("rejected", 1)])
def test_launcher_submits_once_and_only_observes_decisions(capsys, terminal, code):
    statuses = iter(["queued", "awaiting_approval", "awaiting_approval", terminal])
    posts = []

    def serve(request):
        if request.method == "POST":
            posts.append(request.url.path)
            assert json.loads(request.content)["goal"] == GOAL
            return httpx.Response(201, json={"id": "run"})
        assert request.method == "GET"
        if request.url.path == "/api/approvals":
            assert dict(request.url.params) == {"task_id": "run", "status": "pending"}
            return httpx.Response(200, json=[{"id": "delivery", "trigger": "sensitive_tool"}])
        assert request.url.path == "/api/tasks/run"
        return httpx.Response(200, json={"status": next(statuses), "warnings": []})

    origin = "http://showcase.test"
    with httpx.Client(transport=httpx.MockTransport(serve), base_url=origin) as client:
        assert follow(client, origin, wait=lambda _: None) == code
    output = capsys.readouterr().out
    assert posts == ["/api/tasks"]
    assert output.count(origin + "/approvals/delivery") == 1
    assert origin + "/tasks/run" in output and terminal in output
