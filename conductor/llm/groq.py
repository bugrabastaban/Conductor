"""Groq's OpenAI-compatible chat completions API, one HTTP request per attempt."""

import json
from typing import Any

import httpx

from conductor.llm.base import (
    LLMRequest,
    LLMResponse,
    ProviderError,
    ProviderErrorCategory,
    StructuredOutputError,
    TokenUsage,
    ToolCall,
)

_ERROR_CATEGORIES = {
    "json_validate_failed": ProviderErrorCategory.STRUCTURED_OUTPUT_REJECTED,
    "tool_use_failed": ProviderErrorCategory.TOOL_USE_REJECTED,
}


def _error_category(response: httpx.Response) -> ProviderErrorCategory:
    fallback = ProviderErrorCategory.UNCLASSIFIED_HTTP_ERROR
    if len(response.content) > 64 * 1024:
        return fallback
    try:
        body = response.json()
    except (ValueError, RecursionError):
        return fallback
    error = body.get("error") if isinstance(body, dict) else None
    code = error.get("code") if isinstance(error, dict) else None
    return _ERROR_CATEGORIES.get(code, fallback) if isinstance(code, str) else fallback


def _strict_schema(node: dict[str, Any]) -> None:
    """Mark every declared object closed and require all of its named fields."""
    if node.get("type") == "object":
        if node.get("additionalProperties") not in (False, None):
            raise ValueError("Groq strict output requires fixed object properties")
        node["additionalProperties"] = False
        node["required"] = list(node.get("properties", {}))
    for key in ("properties", "$defs"):
        for child in node.get(key, {}).values():
            _strict_schema(child)
    for key in ("items",):
        if isinstance(node.get(key), dict):
            _strict_schema(node[key])
    for key in ("anyOf", "allOf", "oneOf", "prefixItems"):
        for child in node.get(key, []):
            _strict_schema(child)


class GroqProvider:
    def __init__(self, api_key: str, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._api_key = api_key
        self._transport = transport

    async def generate(self, request: LLMRequest) -> LLMResponse:
        try:
            return await self._generate(request)
        except StructuredOutputError:
            raise
        except httpx.RequestError:
            raise RuntimeError("Provider transport failed") from None
        except (ValueError, KeyError, TypeError, IndexError, AttributeError):
            raise ValueError("Provider request or response was invalid") from None

    async def _generate(self, request: LLMRequest) -> LLMResponse:
        payload: dict[str, Any] = {
            "model": request.model,
            "messages": [m.model_dump() for m in request.messages],
            "temperature": request.temperature,
        }
        if request.tools:
            payload["tools"] = [
                {"type": "function", "function": tool.model_dump()} for tool in request.tools
            ]
        if request.response_schema is not None:
            schema = request.response_schema.model_json_schema()
            _strict_schema(schema)
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "response", "strict": True, "schema": schema},
            }
        async with httpx.AsyncClient(transport=self._transport, timeout=30) as client:
            response = await client.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {self._api_key}"},
                json=payload,
            )
        if not response.is_success:
            raise ProviderError(
                response.status_code,
                response.headers.get("retry-after"),
                category=_error_category(response),
            )
        data = response.json()
        choice = data["choices"][0]
        usage = data.get("usage") or {}
        counts = TokenUsage(
            tokens_in=usage.get("prompt_tokens"), tokens_out=usage.get("completion_tokens")
        )
        if choice["finish_reason"] not in ("stop", "tool_calls"):
            if request.response_schema is not None:
                raise StructuredOutputError.incomplete(counts)
            raise ValueError("Groq returned an incomplete response")
        message = choice["message"]
        if message.get("refusal"):
            raise ValueError("Groq refused the request")
        text = message.get("content") or ""
        if request.response_schema is not None and not text:
            raise StructuredOutputError.incomplete(counts)
        return LLMResponse(
            text=text,
            tool_calls=[
                ToolCall(
                    name=t["function"]["name"], arguments=json.loads(t["function"]["arguments"])
                )
                for t in message.get("tool_calls") or []
            ],
            tokens_in=usage.get("prompt_tokens"),
            tokens_out=usage.get("completion_tokens"),
        ).validated(request)
