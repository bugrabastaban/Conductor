"""Command-line interface for Conductor planning."""

import argparse
import asyncio
import json
import os
import shlex
import sys
from collections.abc import Sequence

from pydantic import ValidationError

from conductor.agents.supervisor import PROMPT_VERSION, InvalidPlan, Supervisor
from conductor.config.providers import make_live_calls, make_llm_provider
from conductor.config.settings import Settings
from conductor.llm.live import ReplayMiss
from conductor.schemas import TaskCreate


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="conductor")
    commands = parser.add_subparsers(dest="command", required=True)
    plan_command = commands.add_parser("plan", help="Generate and validate a plan")
    plan_command.add_argument("goal")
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
