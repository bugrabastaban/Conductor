"""Submit the showcase once and follow its real, browser-resolved approvals."""

import os
import re
import subprocess
import sys
import time
from collections.abc import Callable

import httpx

GOAL = (
    "Compare the three cloud plans described in the knowledge pages, compute the 12-month cost "
    "for a team of 5, write a one-page recommendation, and email it to team@example.com."
)


def follow(client: httpx.Client, origin: str, wait: Callable[[float], None] = time.sleep) -> int:
    response = client.post(
        "/api/tasks", json={"goal": GOAL, "user_id": "showcase", "use_memory": False}
    )
    response.raise_for_status()
    key = response.json()["id"]
    print(f"Follow task {key} at {origin}/tasks/{key}", flush=True)
    announced = set()
    while True:
        response = client.get(f"/api/tasks/{key}")
        response.raise_for_status()
        task = response.json()
        status = task["status"]
        if status == "awaiting_approval":
            response = client.get("/api/approvals", params={"task_id": key, "status": "pending"})
            response.raise_for_status()
            for record in response.json():
                if record["id"] not in announced:
                    print(
                        f"Review {record['trigger']} at {origin}/approvals/{record['id']}",
                        flush=True,
                    )
                    announced.add(record["id"])
        elif status in {"completed", "failed", "rejected"}:
            print(f"Task {key} {status}", flush=True)
            for message in [task.get("error"), *task["warnings"], task.get("result")]:
                if message:
                    print(message)
            return 0 if status == "completed" else 1
        wait(1)


def main() -> int:
    suffix = os.environ.get("SHOWCASE_INSTANCE", "")
    if suffix and not re.fullmatch("[a-z0-9][a-z0-9-]{0,31}", suffix):
        print("Invalid SHOWCASE_INSTANCE suffix.", file=sys.stderr)
        return 1
    project = "conductor-showcase" + ("-" + suffix if suffix else "")
    compose = [
        "docker",
        "compose",
        "-p",
        project,
        "-f",
        "docker-compose.yml",
        "-f",
        "docker-compose.demo.yml",
    ]
    print(
        "Scripted showcase: FakeLLM, fixture tools, PostgreSQL and manual browser approval.",
        flush=True,
    )
    try:
        subprocess.run([*compose, "up", "--build", "-d", "--wait"], check=True)
        mapping = subprocess.check_output([*compose, "port", "frontend", "80"], text=True)
        port = int(mapping.strip().rsplit(":", 1)[1])
        origin = f"http://127.0.0.1:{port}"
        with httpx.Client(base_url=origin, trust_env=False, timeout=10) as client:
            return follow(client, origin)
    except (OSError, subprocess.CalledProcessError):
        print("Docker Compose could not start or locate the showcase frontend.", file=sys.stderr)
        return 1
    except httpx.HTTPError as exc:
        print(
            f"Showcase API request failed ({type(exc).__name__}). Check {origin}/tasks.",
            file=sys.stderr,
        )
        return 1
    except KeyboardInterrupt:
        print(
            "Stopped following. Any submitted task remains in the showcase stack.", file=sys.stderr
        )
        return 130


if __name__ == "__main__":
    sys.exit(main())
