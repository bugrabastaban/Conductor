"""Wire the six built-in tools to their registry and injected resources."""

import hashlib
import json
from pathlib import Path
from typing import Protocol

from conductor.config.settings import Settings
from conductor.llm.live import LiveCalls
from conductor.runtime import Clock, IdGenerator
from conductor.schemas import FaultInjection, Specialist, Tool
from conductor.tools.approval import ApprovalSource
from conductor.tools.calculator import calculate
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
    researcher, analyst, writer = Specialist.RESEARCHER, Specialist.ANALYST, Specialist.WRITER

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
        Tool(
            name="web_search",
            description="Search for public web sources.",
            input_schema=SearchInput,
            output_schema=SearchOutput,
            allowed_specialists={researcher},
            sensitive=False,
        ),
        SearchInput,
        web_search,
        empty=lambda _: SearchOutput(results=[]),
    )
    registry.register(
        Tool(
            name="fetch_url",
            description="Read text from a public HTTP(S) page.",
            input_schema=FetchInput,
            output_schema=FetchOutput,
            allowed_specialists={researcher},
            sensitive=False,
            timeout_s=10,
        ),
        FetchInput,
        fetch_url,
        empty=lambda request: FetchOutput(url=request.url, text=""),
    )
    registry.register(
        Tool(
            name="calculator",
            description="Evaluate bounded arithmetic.",
            input_schema=CalculatorInput,
            output_schema=CalculatorOutput,
            allowed_specialists={analyst},
            sensitive=False,
            timeout_s=5,
        ),
        CalculatorInput,
        calculator,
    )
    registry.register(
        Tool(
            name="read_file",
            description="Read a small UTF-8 workspace file.",
            input_schema=ReadFileInput,
            output_schema=ReadFileOutput,
            allowed_specialists={analyst, writer},
            sensitive=False,
        ),
        ReadFileInput,
        read_file,
        empty=lambda _: ReadFileOutput(content=""),
    )
    registry.register(
        Tool(
            name="write_file",
            description="Write a small UTF-8 workspace file.",
            input_schema=WriteFileInput,
            output_schema=WriteFileOutput,
            allowed_specialists={writer},
            sensitive=False,
        ),
        WriteFileInput,
        write_file,
    )
    registry.register(
        Tool(
            name="send_email",
            description="Prepare a simulated email in the workspace outbox after approval.",
            input_schema=SendEmailInput,
            output_schema=SendEmailOutput,
            allowed_specialists={writer},
            sensitive=True,
        ),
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
    workspace: Path = Path("workspace"),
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
        register_builtins(search, pages, Workspace(workspace)),
        recorder,
        clock,
        ids,
        approvals=approvals,
        fault=fault,
        max_calls=settings.max_tool_calls_per_subtask,
        secrets=secrets,
    )
