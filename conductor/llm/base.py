"""Provider-neutral requests, results and errors for a single upstream attempt."""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Literal, Protocol, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator


@dataclass(frozen=True)
class SchemaIssue:
    location: tuple[str | int, ...]
    code: str


class StructuredOutputError(ValueError):
    def __init__(self, issues: tuple[SchemaIssue, ...]) -> None:
        super().__init__("Provider output failed response schema validation")
        self.issues = issues
        self.usage: TokenUsage | None = None
        self.received: str | None = None

    @classmethod
    def from_validation_error(cls, error: ValidationError) -> Self:
        issues = error.errors(include_input=False, include_context=False, include_url=False)
        return cls(tuple(SchemaIssue(issue["loc"], issue["type"]) for issue in issues))

    @classmethod
    def incomplete(cls, usage: "TokenUsage | None" = None) -> Self:
        error = cls((SchemaIssue((), "incomplete_response"),))
        error.usage = usage
        return error


class Message(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str


class ToolDefinition(BaseModel):
    name: str
    description: str
    parameters: dict[str, Any]


class LLMRequest(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    model: str = Field(min_length=1)
    messages: list[Message] = Field(min_length=1)
    tools: list[ToolDefinition] = Field(default_factory=list)
    temperature: float = 0.0
    run_index: int = Field(default=0, ge=0)
    response_schema: type[BaseModel] | None = Field(default=None, exclude=True)


class ToolCall(BaseModel):
    name: str = Field(min_length=1)
    arguments: dict[str, Any]


class CallResult(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)
    latency_ms: int = Field(default=0, ge=0)
    cached: bool = False


class TokenUsage(CallResult):
    tokens_in: int | None = Field(default=None, ge=0)
    tokens_out: int | None = Field(default=None, ge=0)


class LLMResponse(TokenUsage):
    text: str = ""
    tool_calls: list[ToolCall] = Field(default_factory=list)

    @model_validator(mode="after")
    def require_content(self) -> Self:
        if not self.text and not self.tool_calls:
            raise ValueError("Provider returned no content")
        return self

    def validated(self, request: LLMRequest) -> Self:
        if request.response_schema is not None:
            try:
                request.response_schema.model_validate_json(self.text)
            except ValidationError as error:
                failure = StructuredOutputError.from_validation_error(error)
                failure.usage = TokenUsage(
                    tokens_in=self.tokens_in, tokens_out=self.tokens_out, cached=self.cached
                )
                failure.received = self.text
                raise failure from None
        return self


class ProviderErrorCategory(StrEnum):
    STRUCTURED_OUTPUT_REJECTED = "structured_output_rejected"
    TOOL_USE_REJECTED = "tool_use_rejected"
    UNCLASSIFIED_HTTP_ERROR = "unclassified_http_error"


class ProviderError(RuntimeError):
    def __init__(
        self,
        status: int,
        retry_after: str | None = None,
        *,
        category: ProviderErrorCategory | None = None,
    ) -> None:
        super().__init__(f"Provider returned HTTP {status}")
        self.status = status
        self.retry_after = retry_after
        self.category = category

    def diagnostic(self, request_key: str) -> dict[str, str]:
        if self.category is None:
            return {}
        return {"error_category": self.category.value, "request_key": request_key}


class LLMProvider(Protocol):
    async def generate(self, request: LLMRequest) -> LLMResponse: ...


class FakeLLM:
    def __init__(self, script: Sequence[LLMResponse | Exception]) -> None:
        self._script = iter(script)
        self.requests: list[LLMRequest] = []

    async def generate(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request.model_copy(deep=True))
        item = next(self._script, None)
        if item is None:
            raise AssertionError("FakeLLM script exhausted")
        if isinstance(item, Exception):
            raise item
        return item.model_copy(deep=True).validated(request)
