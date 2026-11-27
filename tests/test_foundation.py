from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import inspect

from conductor.api.main import create_app
from conductor.config.settings import Settings
from conductor.db.session import make_engine


def test_settings_load_dotenv_with_environment_precedence(tmp_path, monkeypatch):
    dotenv = tmp_path / ".env"
    dotenv.write_text(
        "LLM_PROVIDER=groq\n"
        "GROQ_MODEL=fixture-model\n"
        "GROQ_RPM=12\n"
        "GROQ_API_KEY=fixture-secret\n"
        "MAX_PARALLEL=4\n"
        "REVIEWER_PASS_SCORE=\n"
        "SPIKE_UNUSED_SETTING=unrelated\n",
        encoding="utf-8",
    )
    for name in (
        "LLM_PROVIDER",
        "GROQ_MODEL",
        "GROQ_API_KEY",
        "MAX_PARALLEL",
        "REVIEWER_PASS_SCORE",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GROQ_RPM", "20")

    settings = Settings(_env_file=dotenv)

    assert settings.llm_provider == "groq"
    assert settings.llm_model == "fixture-model"
    assert settings.provider_rpm["groq"] == 20
    assert settings.max_parallel == 4
    assert settings.reviewer_pass_score == 0.75
    assert "fixture-secret" not in repr(settings)


def test_health_creates_tables_at_startup(tmp_path: Path):
    database_url = f"sqlite:///{(tmp_path / 'conductor.db').as_posix()}"
    config = Settings(_env_file=None, gemini_api_key=None, groq_api_key=None)
    app = create_app(settings=config, database_url=database_url)

    with TestClient(app) as client:
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}

        engine = make_engine(database_url)
        try:
            assert set(inspect(engine).get_table_names()) == {
                "tasks",
                "trace_events",
                "approvals",
                "task_active_segments",
                "task_memory_writes",
                "task_events",
                "event_cursor",
            }
        finally:
            engine.dispose()
