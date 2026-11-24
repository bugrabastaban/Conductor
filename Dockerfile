FROM python:3.11-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.6 /uv /bin/uv

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev
COPY conductor/ conductor/
COPY datasets/tool_fixtures/ datasets/tool_fixtures/

CMD ["/app/.venv/bin/uvicorn", "conductor.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
