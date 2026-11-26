from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from itertools import count

import pytest
from sqlalchemy.orm import sessionmaker
from test_graph import draft, sub

from conductor.db.approvals import AlreadyResolved, Approvals, Intent, Resolution
from conductor.db.session import create_tables, make_engine
from conductor.db.tasks import Tasks
from conductor.runtime import FixedClock, FixedIdGenerator
from conductor.schemas import ApprovalContext, Plan, TaskCreate


@pytest.fixture
def repo(tmp_path):
    engine = make_engine(f"sqlite:///{(tmp_path / 'db').as_posix()}")
    create_tables(engine)
    tasks = Tasks(
        sessionmaker(engine),
        FixedClock(datetime(2026, 1, 1, tzinfo=UTC)),
        FixedIdGenerator(str(i) for i in count()),
    )
    store = Approvals(tasks, 8)
    task = tasks.create(TaskCreate(goal="Prepare a rail pass report"))
    intent = Intent(
        task_id=task.id,
        subtask_id="s1",
        trigger="sensitive_tool",
        occurrence="1:1",
        proposal={
            "tool": "send_email",
            "arguments": {"to": "one@example.test", "subject": "Fares", "body": "Report"},
        },
        reasoning="Email requires approval.",
    )
    with tasks.sessions.begin() as session:
        plan = Plan.model_validate_json(draft(sub(1, tools=["send_email"])).text)
        store.create(session, intent, ApprovalContext(goal=task.goal, plan=plan, step="s1"))
    yield store, intent
    engine.dispose()


def test_invalid_then_concurrent_resolve(repo):
    store, intent = repo
    with pytest.raises(ValueError):
        store.resolve(intent.id, Resolution(decision="modify", payload={"to": "bad"}))
    assert store.get(intent.id).status == "pending"

    def resolve(_):
        try:
            return store.resolve(intent.id, Resolution(decision="approve")).status
        except AlreadyResolved:
            return "conflict"

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(resolve, range(2))) == ["conflict", "resolved"]
    assert resolve(0) == "conflict"


def test_low_confidence_interrupt_and_trusted_resume(tmp_path):
    import asyncio

    from test_graph import Harness, draft, finish, sub, write

    from conductor.schemas import Approval

    h = Harness(tmp_path, [draft(sub(1), confidence=0.1), write(), finish()])
    paused = asyncio.run(h.run())
    intent = Intent.model_validate(paused["intents"][0])
    assert intent.trigger == "low_plan_confidence" and len(h.fake.requests) == 1
    now = h.clock.now()

    def decision(key):
        assert key == intent.id
        return Approval(
            id=key,
            task_id="task",
            level="approve_plan",
            trigger=intent.trigger,
            status="resolved",
            context=ApprovalContext(goal=paused["goal"], step="plan"),
            proposed_action=intent.proposal,
            reasoning=intent.reasoning,
            related_memories=[],
            decision="approve",
            created_at=now,
            resolved_at=now,
        )

    done = asyncio.run(h.run(read_decision=decision, resume=True))
    assert done["result"] and not done["error"] and done["approvals"] == [intent.id]
