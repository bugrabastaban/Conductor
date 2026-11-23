"""Persist an interrupt in Postgres and resume it in a fresh process."""

import argparse
import json
import os
from threading import Event
from time import perf_counter
from typing import NotRequired, TypedDict

import psycopg
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt


class State(TypedDict):
    question: str
    approved: NotRequired[bool]


def request_approval(state: State) -> dict[str, bool]:
    return {"approved": interrupt(state["question"])}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("pause", "resume"))
    parser.add_argument("--thread-id", required=True)
    args = parser.parse_args()

    dsn = os.getenv("SPIKE_POSTGRES_DSN", "").strip()
    if not dsn:
        raise SystemExit("Set SPIKE_POSTGRES_DSN to the local spike database URL.")

    builder = StateGraph(State)
    builder.add_node("approval", request_approval)
    builder.add_edge(START, "approval")
    builder.add_edge("approval", END)
    config: RunnableConfig = {"configurable": {"thread_id": args.thread_id}}

    started = perf_counter()
    try:
        with PostgresSaver.from_conn_string(dsn) as saver:
            saver.setup()
            graph = builder.compile(checkpointer=saver)
            previous = graph.get_state(config)

            if args.action == "pause":
                if previous.created_at is not None:
                    raise SystemExit("This thread already has a checkpoint. Choose a fresh ID.")
                graph.invoke({"question": "Approve the example step?"}, config, durability="sync")
                paused = graph.get_state(config)
                if not paused.interrupts:
                    raise SystemExit("The graph did not persist the expected interrupt.")
                print(
                    json.dumps(
                        {
                            "status": "paused",
                            "thread_id": args.thread_id,
                            "interrupt": paused.interrupts[0].value,
                            "pid": os.getpid(),
                            "elapsed_s": round(perf_counter() - started, 3),
                        }
                    ),
                    flush=True,
                )
                Event().wait()
                return

            if not previous.interrupts:
                raise SystemExit("No pending interrupt. Pause a run and reuse its exact thread ID.")
            result = graph.invoke(Command(resume=True), config, durability="sync")
            if result.get("approved") is not True or graph.get_state(config).next:
                raise SystemExit("The graph did not finish with the resumed approval.")
            print(
                json.dumps(
                    {
                        "status": "resumed",
                        "thread_id": args.thread_id,
                        "approved": result["approved"],
                        "pid": os.getpid(),
                        "elapsed_s": round(perf_counter() - started, 3),
                    }
                )
            )
    except psycopg.Error:
        raise SystemExit(
            "Postgres connection or checkpoint setup failed. "
            "Check the local service, SPIKE_POSTGRES_DSN, and database permissions."
        ) from None
    except KeyboardInterrupt:
        raise SystemExit(130) from None


if __name__ == "__main__":
    main()
