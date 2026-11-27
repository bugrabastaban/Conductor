"""FastAPI application and startup lifecycle."""

from asyncio import to_thread
from collections.abc import AsyncIterator, Callable
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg import AsyncConnection
from sqlalchemy import URL, make_url
from sqlalchemy.orm import sessionmaker
from starlette.responses import Response

from conductor.api.analytics import router as analytics_router
from conductor.api.approvals import router as approval_router
from conductor.api.events import router as events_router
from conductor.api.memories import router as memory_router
from conductor.api.tasks import router
from conductor.config.providers import make_live_calls, make_llm_provider
from conductor.config.settings import Settings
from conductor.db.session import create_tables, make_engine
from conductor.db.tasks import Tasks
from conductor.graph.service import TaskService
from conductor.graph.state import checkpoint_serializer
from conductor.llm.base import LLMProvider
from conductor.memory.embedding import EmbeddingProvider, MiniLM
from conductor.memory.service import MemoryService
from conductor.memory.store import MemoryStore
from conductor.runtime import Clock, IdGenerator, RealClock, RealIdGenerator


def create_app(
    *,
    settings: Settings | None = None,
    database_url: str | URL | None = None,
    factory: Callable[[], LLMProvider] | None = None,
    workspace: Path = Path("workspace"),
    clock: Clock | None = None,
    ids: IdGenerator | None = None,
    checkpoint_saver: BaseCheckpointSaver[Any] | None = None,
    embeddings: EmbeddingProvider | None = None,
    memory_enabled: bool = True,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        config = settings if settings is not None else Settings()
        url = make_url(database_url if database_url is not None else config.database_url)
        engine = make_engine(url)
        try:
            async with AsyncExitStack() as stack:
                saver: BaseCheckpointSaver[Any]
                if url.get_backend_name() == "sqlite":
                    saver = checkpoint_saver or InMemorySaver(serde=checkpoint_serializer())
                else:
                    pg = await stack.enter_async_context(
                        AsyncPostgresSaver.from_conn_string(
                            url.set(drivername="postgresql").render_as_string(hide_password=False),
                            serde=checkpoint_serializer(),
                        )
                    )
                    assert isinstance(pg.conn, AsyncConnection)
                    cursor = await pg.conn.execute(
                        "SELECT pg_try_advisory_lock(1648631511) AS acquired"
                    )
                    row = await cursor.fetchone()
                    if not row or not row["acquired"]:
                        raise RuntimeError("Another Conductor execution service owns this database")
                    await pg.setup()
                    saver = pg
                await to_thread(create_tables, engine)
                application.state.settings = config
                sessions = sessionmaker(engine)
                application.state.sessions = sessions
                calls = make_live_calls(config)
                application.state.live_calls = calls
                tasks = Tasks(
                    sessions,
                    clock or RealClock(),
                    ids or RealIdGenerator(),
                    [
                        secret.get_secret_value()
                        for secret in (
                            config.gemini_api_key,
                            config.groq_api_key,
                            config.tavily_api_key,
                            config.postgres_password,
                        )
                        if secret is not None
                    ]
                    + ([url.password] if url.password else []),
                )
                memory = (
                    MemoryService(
                        MemoryStore(config.memory_dir),
                        embeddings if embeddings is not None else MiniLM(config.embedding_model),
                        tasks.trace.secrets,
                    )
                    if memory_enabled
                    else None
                )
                service = TaskService(
                    tasks,
                    config,
                    calls,
                    factory or (lambda: make_llm_provider(config)),
                    saver,
                    workspace,
                    memory=memory,
                )
                application.state.task_service = service
                await service.reconcile()
                service.start()
                try:
                    yield
                finally:
                    await service.close()
        finally:
            await to_thread(engine.dispose)

    application = FastAPI(title="Conductor", lifespan=lifespan)
    application.include_router(router)
    application.include_router(approval_router)
    application.include_router(events_router)
    application.include_router(analytics_router)
    application.include_router(memory_router)

    @application.exception_handler(RequestValidationError)
    async def safe_validation_error(request: Request, error: RequestValidationError) -> Response:
        if request.method == "POST" and request.url.path.startswith("/approvals/"):
            return JSONResponse(status_code=422, content={"detail": "invalid_payload"})
        return await request_validation_exception_handler(request, error)

    @application.get("/health")
    async def health() -> dict[str, Literal["ok"]]:
        return {"status": "ok"}

    return application


app = create_app()
