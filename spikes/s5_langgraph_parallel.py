"""Fan out three LangGraph branches with an active-branch limit of two."""

import asyncio
import json
import operator
from time import perf_counter
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send


class GraphInput(TypedDict):
    jobs: list[int]


class State(GraphInput):
    finished: Annotated[list[int], operator.add]
    joined: list[int]


class BranchInput(TypedDict):
    job: int


def fan_out(state: State) -> list[Send]:
    return [Send("worker", {"job": job}) for job in state["jobs"]]


def join(state: State) -> dict[str, list[int]]:
    return {"joined": sorted(state["finished"])}


async def main() -> None:
    jobs = [1, 2, 3]
    active = peak = 0
    events: list[dict[str, int | str]] = []
    started = perf_counter()

    async def worker(state: BranchInput) -> dict[str, list[int]]:
        nonlocal active, peak
        job = state["job"]
        active += 1
        peak = max(peak, active)
        events.append({"job": job, "event": "start", "active": active})
        try:
            await asyncio.sleep(0.2)
        finally:
            active -= 1
            events.append({"job": job, "event": "finish", "active": active})
        return {"finished": [job]}

    builder = StateGraph(State, input_schema=GraphInput)
    builder.add_node("worker", worker)
    builder.add_node("join", join)
    builder.add_conditional_edges(START, fan_out, ["worker"])
    builder.add_edge("worker", "join")
    builder.add_edge("join", END)
    graph = builder.compile()
    result = await graph.ainvoke({"jobs": jobs}, {"max_concurrency": 2})
    print(
        json.dumps(
            {
                "peak_active": peak,
                "events": events,
                "joined": result["joined"],
                "elapsed_s": round(perf_counter() - started, 3),
            },
            indent=2,
        )
    )
    if peak != 2 or result["joined"] != jobs:
        raise SystemExit("Expected all three joined results and exactly two overlapping branches.")


if __name__ == "__main__":
    asyncio.run(main())
