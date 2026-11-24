"""Wire the six built-in tools to their registry and injected resources."""

import hashlib
import json
from pathlib import Path
from typing import Protocol

from conductor.config.settings import Settings
from conductor.llm.live import LiveCalls
from conductor.runtime import Clock, IdGenerator
from conductor.schemas import FaultInjection
from conductor.tools.approval import ApprovalSource
from conductor.tools.calculator import calculate
from conductor.tools.catalog import builtin_tools
from conductor.tools.executor import ToolExecutor
from conductor.tools.fetch import Fetcher
from conductor.tools.fixtures import Fixtures
from conductor.tools.registry import Execution, ToolRegistry
from conductor.tools.schemas import (
    CalculatorInput,
    CalculatorOutput,
    FetchInput,
    FetchOutput,
    ReadFileInput,
    ReadFileOutput,
    SearchInput,
    SearchOutput,
    SendEmailInput,
    SendEmailOutput,
    ToolFailure,
    WriteFileInput,
    WriteFileOutput,
)
from conductor.tools.search import SearchProvider, TavilySearch
from conductor.tools.workspace import Workspace
from conductor.trace.recorder import TraceRecorder


class PageProvider(Protocol):
    async def fetch(self, url: str) -> FetchOutput: ...


def register_builtins(
    search: SearchProvider, pages: PageProvider, workspace: Workspace
) -> ToolRegistry:
    registry = ToolRegistry()
    metadata = {tool.name: tool for tool in builtin_tools()}

    async def web_search(arguments: SearchInput, execution: Execution) -> SearchOutput:
        return await search.search(arguments.query, run_index=execution.run_index)

    async def fetch_url(arguments: FetchInput, execution: Execution) -> FetchOutput:
        return await pages.fetch(arguments.url)

    async def calculator(arguments: CalculatorInput, execution: Execution) -> CalculatorOutput:
        result = calculate(arguments.expression)
        execution.check_deadline()
        return CalculatorOutput(result=result)

    async def read_file(arguments: ReadFileInput, execution: Execution) -> ReadFileOutput:
        return ReadFileOutput(content=workspace.read(arguments.path, execution.check_deadline))

    async def write_file(arguments: WriteFileInput, execution: Execution) -> WriteFileOutput:
        written = workspace.write(arguments.path, arguments.content, execution.check_deadline)
        return WriteFileOutput(path=arguments.path, bytes_written=written)

    async def send_email(arguments: SendEmailInput, execution: Execution) -> SendEmailOutput:
        approval_id = execution.approval_id
        if approval_id is None:
            raise ToolFailure("approval_required", "Email tool requires a recorded approval.")
        # A repeated execution of this approval refers to the same simulated artifact.
        identifier = hashlib.sha256(approval_id.encode("utf-8")).hexdigest()
        content = json.dumps(arguments.model_dump(mode="json"), ensure_ascii=False)
        path = workspace._write_outbox(f"{identifier}.json", content, execution.check_deadline)
        return SendEmailOutput(id=identifier, path=path)

    registry.register(
        metadata["web_search"],
        SearchInput,
        web_search,
        empty=lambda _: SearchOutput(results=[]),
    )
    registry.register(
        metadata["fetch_url"],
        FetchInput,
        fetch_url,
        empty=lambda request: FetchOutput(url=request.url, text=""),
    )
    registry.register(
        metadata["calculator"],
        CalculatorInput,
        calculator,
    )
    registry.register(
        metadata["read_file"],
        ReadFileInput,
        read_file,
        empty=lambda _: ReadFileOutput(content=""),
    )
    registry.register(
        metadata["write_file"],
        WriteFileInput,
        write_file,
    )
    registry.register(
        metadata["send_email"],
        SendEmailInput,
        send_email,
    )
    return registry


def make_tool_executor(
    settings: Settings,
    live_calls: LiveCalls,
    recorder: TraceRecorder,
    clock: Clock,
    ids: IdGenerator,
    *,
    workspace: Path | Workspace = Path("workspace"),
    fixture_root: Path = Path("datasets/tool_fixtures"),
    approvals: ApprovalSource | None = None,
    fault: FaultInjection | None = None,
) -> ToolExecutor:
    search: SearchProvider
    pages: PageProvider
    if settings.tools_mode == "fixture":
        search = pages = Fixtures(fixture_root)
    else:
        search = TavilySearch(live_calls, settings.tavily_api_key)
        pages = Fetcher()
    secrets = [
        key.get_secret_value()
        for key in (
            settings.gemini_api_key,
            settings.groq_api_key,
            settings.tavily_api_key,
            settings.postgres_password,
        )
        if key is not None
    ]
    return ToolExecutor(
        register_builtins(
            search, pages, workspace if isinstance(workspace, Workspace) else Workspace(workspace)
        ),
        recorder,
        clock,
        ids,
        approvals=approvals,
        fault=fault,
        max_calls=settings.max_tool_calls_per_subtask,
        secrets=secrets,
    )
