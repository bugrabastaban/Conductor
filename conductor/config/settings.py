"""Environment-overridable application settings."""

from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL

from conductor.config import defaults
from conductor.schemas import FaultInjection

LLMName = Literal["gemini", "groq"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
        hide_input_in_errors=True,
    )

    env: str = "dev"
    fault_injection: FaultInjection | None = None
    tools_mode: Literal["fixture", "live"] = "fixture"
    eval_mode: Literal["live", "replay"] = "replay"
    supervisor_prompt_version: Literal["v2", "v3"] = "v2"
    cache_dir: Path = Path(".cache")
    llm_provider: LLMName = "gemini"
    gemini_api_key: SecretStr | None = None
    groq_api_key: SecretStr | None = None
    tavily_api_key: SecretStr | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    groq_model: str = "openai/gpt-oss-120b"
    embedding_model: str = "all-MiniLM-L6-v2"
    memory_dir: Path = Path(".cache/memory")
    gemini_rpm: int = Field(default=15, gt=0)
    gemini_daily_call_budget: int = Field(default=500, gt=0)
    groq_rpm: int = Field(default=30, gt=0)
    groq_daily_call_budget: int = Field(default=1000, gt=0)
    tavily_rpm: int | None = Field(default=None, gt=0)
    tavily_daily_call_budget: int | None = Field(default=None, gt=0)

    postgres_host: str = "127.0.0.1"
    postgres_port: int = Field(default=5432, ge=1, le=65535)
    postgres_password: SecretStr = SecretStr("conductor")

    max_concurrent_tasks: int = Field(default=defaults.MAX_CONCURRENT_TASKS, gt=0)
    plan_confidence_min: float = Field(default=defaults.PLAN_CONFIDENCE_MIN, ge=0, le=1)
    reviewer_pass_score: float = Field(default=defaults.REVIEWER_PASS_SCORE, ge=0, le=1)
    max_review_cycles: int = Field(default=defaults.MAX_REVIEW_CYCLES, ge=0)
    max_subtask_retries: int = Field(default=defaults.MAX_SUBTASK_RETRIES, ge=0)
    max_parallel: int = Field(default=defaults.MAX_PARALLEL, gt=0)
    max_subtasks: int = Field(default=defaults.MAX_SUBTASKS, gt=0)
    max_tool_calls_per_subtask: int = Field(default=defaults.MAX_TOOL_CALLS_PER_SUBTASK, gt=0)
    task_timeout_s: int = Field(default=defaults.TASK_TIMEOUT_S, gt=0)
    soft_budget_usd: float = Field(default=defaults.SOFT_BUDGET_USD, ge=0)
    memory_top_k: int = Field(default=defaults.MEMORY_TOP_K, gt=0)
    memory_min_relevance: float = Field(default=defaults.MEMORY_MIN_RELEVANCE, ge=-1, le=1)

    @property
    def database_url(self) -> URL:
        return URL.create(
            "postgresql+psycopg",
            username="conductor",
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database="conductor",
        )

    @property
    def llm_model(self) -> str:
        return self.gemini_model if self.llm_provider == "gemini" else self.groq_model

    @property
    def provider_rpm(self) -> dict[str, int]:
        limits = {"gemini": self.gemini_rpm, "groq": self.groq_rpm}
        if self.tavily_rpm is not None:
            limits["tavily"] = self.tavily_rpm
        return limits
