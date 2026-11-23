"""Input and output contracts for the built-in tools."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class ToolModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


class ToolError(ToolModel):
    error: str
    message: str
    retryable: bool = False


class ToolFailure(Exception):
    def __init__(self, code: str, message: str, *, retryable: bool = False) -> None:
        super().__init__(code)
        self.result = ToolError(error=code, message=message, retryable=retryable)


class SearchInput(ToolModel):
    query: Annotated[NonBlank, Field(max_length=2_000)]


class SearchHit(ToolModel):
    title: str
    url: str
    snippet: str


class SearchOutput(ToolModel):
    results: Annotated[list[SearchHit], Field(max_length=5)]


class FetchInput(ToolModel):
    url: Annotated[NonBlank, Field(max_length=8_192)]


class FetchOutput(ToolModel):
    url: str
    text: Annotated[str, Field(max_length=8_000)]


class CalculatorInput(ToolModel):
    expression: Annotated[NonBlank, Field(max_length=2_000)]


class CalculatorOutput(ToolModel):
    result: Annotated[int | float, Field(allow_inf_nan=False)]


class ReadFileInput(ToolModel):
    path: Annotated[str, Field(min_length=1, max_length=1_024)]


class ReadFileOutput(ToolModel):
    content: str


class WriteFileInput(ReadFileInput):
    content: Annotated[str, Field(max_length=100_000)]


class WriteFileOutput(ToolModel):
    path: str
    bytes_written: Annotated[int, Field(ge=0, le=100_000)]


class SendEmailInput(ToolModel):
    to: Annotated[NonBlank, Field(max_length=320)]
    subject: Annotated[str, Field(max_length=998)]
    body: Annotated[str, Field(max_length=100_000)]


class SendEmailOutput(ToolModel):
    id: str
    path: str
    simulated: Literal[True] = True
