"""Google GenAI adapter. Each invocation makes one asynchronous model request."""

import httpx
from google import genai
from google.genai import errors, types

from conductor.llm.base import (
    LLMRequest,
    LLMResponse,
    ProviderError,
    StructuredOutputError,
    TokenUsage,
    ToolCall,
)


class GeminiProvider:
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
        instructions = []
        contents: list[types.Content] = []
        for message in request.messages:
            if message.role == "system":
                if contents:
                    raise ValueError("Gemini requires system instructions before conversation")
                instructions.append(message.content)
            else:
                contents.append(
                    types.Content(
                        role="model" if message.role == "assistant" else "user",
                        parts=[types.Part(text=message.content)],
                    )
                )
        config = types.GenerateContentConfig(
            temperature=request.temperature,
            system_instruction="\n".join(instructions) or None,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
        if request.tools:
            config.tools = [
                types.Tool(
                    function_declarations=[
                        types.FunctionDeclaration(
                            name=t.name,
                            description=t.description,
                            parameters_json_schema=t.parameters,
                        )
                        for t in request.tools
                    ]
                )
            ]
        if request.response_schema is not None:
            config.response_mime_type = "application/json"
            config.response_json_schema = request.response_schema.model_json_schema()
        try:
            async with httpx.AsyncClient(transport=self._transport) as transport:
                with genai.Client(
                    enterprise=False,
                    api_key=self._api_key,
                    http_options=types.HttpOptions(
                        timeout=30_000,
                        httpx_async_client=transport,
                        retry_options=types.HttpRetryOptions(attempts=1),
                    ),
                ) as client:
                    async with client.aio as aio:
                        response = await aio.models.generate_content(
                            model=request.model, contents=contents, config=config
                        )
        except errors.APIError as exc:
            headers = getattr(exc.response, "headers", {})
            raise ProviderError(exc.code, headers.get("retry-after")) from None
        usage = response.usage_metadata
        total = usage.total_token_count if usage else None
        prompt = usage.prompt_token_count if usage else None
        output = usage.candidates_token_count if usage else None
        if total is not None and prompt is not None:
            output = total - prompt
        counts = TokenUsage(tokens_in=prompt, tokens_out=output)
        if (
            not response.candidates
            or response.candidates[0].finish_reason != types.FinishReason.STOP
        ):
            if request.response_schema is not None:
                raise StructuredOutputError.incomplete(counts)
            raise ValueError("Gemini returned an incomplete response")
        text = response.text or ""
        if request.response_schema is not None and not text:
            raise StructuredOutputError.incomplete(counts)
        return LLMResponse(
            text=text,
            tool_calls=[
                ToolCall(name=f.name or "", arguments=f.args or {})
                for f in response.function_calls or []
            ],
            tokens_in=prompt,
            tokens_out=output,
        ).validated(request)
