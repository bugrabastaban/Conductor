"""Command-line interface for Conductor planning."""

import argparse
import asyncio
import json
import os
import shlex
import sys
import time
from collections.abc import Sequence

import httpx
from pydantic import ValidationError

from conductor.agents.supervisor import PROMPT_VERSION, InvalidPlan, Supervisor
from conductor.config.providers import make_live_calls, make_llm_provider
from conductor.config.settings import Settings
from conductor.llm.live import ReplayMiss
from conductor.schemas import Task, TaskCreate, TaskStatus


def run_goal(goal: str) -> int:
    with httpx.Client(base_url="http://127.0.0.1:8000", trust_env=False) as client:
        response = client.post("/tasks", json={"goal": goal})
        response.raise_for_status()
        task = Task.model_validate(response.json())
        while task.status in (TaskStatus.QUEUED, TaskStatus.PLANNING, TaskStatus.RUNNING):
            response = client.get(f"/tasks/{task.id}")
            response.raise_for_status()
            task = Task.model_validate(response.json())
            if task.status in (TaskStatus.QUEUED, TaskStatus.PLANNING, TaskStatus.RUNNING):
                time.sleep(0.25)
        print(task.model_dump_json(indent=2))
        return 0 if task.status == TaskStatus.COMPLETED else 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="conductor")
    commands = parser.add_subparsers(dest="command", required=True)
    plan_command = commands.add_parser("plan", help="Generate and validate a plan")
    plan_command.add_argument("goal")
    commands.add_parser("run", help="Run a goal through the local backend").add_argument("goal")
    if argv is None:
        argv = sys.argv[1:]
        if not argv and (make_args := os.getenv("CONDUCTOR_CLI_ARGS")):
            try:
                argv = shlex.split(make_args)
            except ValueError:
                parser.error("ARGS must contain balanced quotes.")
    args = parser.parse_args(argv)
    try:
        goal = TaskCreate(goal=args.goal).goal
    except ValidationError:
        parser.error("goal must be between 10 and 2,000 characters.")

    if args.command == "run":
        try:
            return run_goal(goal)
        except (httpx.HTTPError, ValueError):
            print('{"error":"task_api_unavailable"}', file=sys.stderr)
            return 1
    try:
        settings = Settings()
        supervisor = Supervisor(
            make_live_calls(settings),
            settings.llm_provider,
            settings.llm_model,
            lambda: make_llm_provider(settings),
            max_subtasks=settings.max_subtasks,
        )
        result = asyncio.run(supervisor.plan(goal))
    except InvalidPlan as error:
        print(
            json.dumps(
                {
                    "error": error.code,
                    "validation": {"valid": False, "errors": error.errors},
                    "prompt_version": PROMPT_VERSION,
                },
                indent=2,
            )
        )
        return 1
    except ReplayMiss:
        print(
            json.dumps(
                {
                    "error": "replay_cache_miss",
                    "message": "No cached plan response matches this request.",
                }
            ),
            file=sys.stderr,
        )
        return 1
    except (RuntimeError, ValueError, OSError):
        print(
            json.dumps(
                {
                    "error": "planning_unavailable",
                    "message": "Check the planner configuration and provider availability.",
                }
            ),
            file=sys.stderr,
        )
        return 1

    print(
        json.dumps(
            {
                "plan": result.plan.model_dump(mode="json"),
                "validation": {"valid": True, "errors": [], "attempts": result.attempts},
                "prompt_version": result.prompt_version,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
