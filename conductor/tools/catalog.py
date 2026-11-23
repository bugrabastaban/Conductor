"""Built-in tool metadata shared by registration and plan validation."""

from conductor.schemas import Specialist, Tool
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
    WriteFileInput,
    WriteFileOutput,
)


def builtin_tools() -> tuple[Tool, ...]:
    researcher, analyst, writer = Specialist.RESEARCHER, Specialist.ANALYST, Specialist.WRITER
    return (
        Tool(
            name="web_search",
            description="Search for public web sources.",
            input_schema=SearchInput,
            output_schema=SearchOutput,
            allowed_specialists={researcher},
            sensitive=False,
        ),
        Tool(
            name="fetch_url",
            description="Read text from a public HTTP(S) page.",
            input_schema=FetchInput,
            output_schema=FetchOutput,
            allowed_specialists={researcher},
            sensitive=False,
            timeout_s=10,
        ),
        Tool(
            name="calculator",
            description="Evaluate bounded arithmetic.",
            input_schema=CalculatorInput,
            output_schema=CalculatorOutput,
            allowed_specialists={analyst},
            sensitive=False,
            timeout_s=5,
        ),
        Tool(
            name="read_file",
            description="Read a small UTF-8 workspace file.",
            input_schema=ReadFileInput,
            output_schema=ReadFileOutput,
            allowed_specialists={analyst, writer},
            sensitive=False,
        ),
        Tool(
            name="write_file",
            description="Write a small UTF-8 workspace file.",
            input_schema=WriteFileInput,
            output_schema=WriteFileOutput,
            allowed_specialists={writer},
            sensitive=False,
        ),
        Tool(
            name="send_email",
            description="Prepare a simulated email in the workspace outbox after approval.",
            input_schema=SendEmailInput,
            output_schema=SendEmailOutput,
            allowed_specialists={writer},
            sensitive=True,
        ),
    )
