"""FastAPI application and startup lifecycle."""

from asyncio import to_thread
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI
from sqlalchemy import URL
from sqlalchemy.orm import sessionmaker

from conductor.config.providers import make_live_calls
from conductor.config.settings import Settings
from conductor.db.session import create_tables, make_engine


def create_app(
    *, settings: Settings | None = None, database_url: str | URL | None = None
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        config = settings if settings is not None else Settings()
        engine = make_engine(database_url if database_url is not None else config.database_url)
        try:
            await to_thread(create_tables, engine)
            application.state.settings = config
            application.state.sessions = sessionmaker(engine)
            application.state.live_calls = make_live_calls(config)
            yield
        finally:
            await to_thread(engine.dispose)

    application = FastAPI(title="Conductor", lifespan=lifespan)

    @application.get("/health")
    async def health() -> dict[str, Literal["ok"]]:
        return {"status": "ok"}

    return application


app = create_app()
