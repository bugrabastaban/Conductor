from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from itertools import count

import pytest
from sqlalchemy.orm import sessionmaker

from conductor.db.approvals import AlreadyResolved, Approvals, Intent, Resolution
from conductor.db.session import create_tables, make_engine
from conductor.db.tasks import Tasks
from conductor.runtime import FixedClock, FixedIdGenerator
from conductor.schemas import ApprovalContext, TaskCreate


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
        store.create(session, intent, ApprovalContext(goal=task.goal, step="s1"))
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
