"""Gemini models through the Google Gen AI API."""

from collections.abc import AsyncIterator, Iterator, Sequence
from contextlib import contextmanager
from typing import Any

import httpx2
from google import genai
from google.genai import errors, types

from coach.llm.base import (
    AssistantMessage,
    Capabilities,
    Completion,
    ErrorKind,
    LLMError,
    LLMRequest,
    Message,
    NativeTurn,
    StopReason,
    StreamEvent,
    TextDelta,
    ToolCall,
    ToolResult,
    Usage,
    UserMessage,
    kind_for_status,
)

REFUSALS = {
    types.FinishReason.SAFETY,
    types.FinishReason.RECITATION,
    types.FinishReason.BLOCKLIST,
    types.FinishReason.PROHIBITED_CONTENT,
    types.FinishReason.SPII,
}
THINKING_LEVELS = {
    "low": types.ThinkingLevel.LOW,
    "medium": types.ThinkingLevel.MEDIUM,
    "high": types.ThinkingLevel.HIGH,
}


class GeminiProvider:
    id = "gemini"

    def __init__(self, api_key: str, base_url: str | None = None, retry_delay: float = 1):
        # Unlike the other SDKs, this one only retries when told to. Rate limits (429) are left
        # out, because trying again would use up more of a free quota.
        retries = types.HttpRetryOptions(
            attempts=3, initial_delay=retry_delay, http_status_codes=[500, 502, 503, 504]
        )
        self._client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(base_url=base_url, retry_options=retries),
        )

    async def capabilities(self, model: str) -> Capabilities:
        return Capabilities()

    async def runs_locally(self, model: str) -> bool:
        return False

    async def complete(self, request: LLMRequest) -> Completion:
        with _translate_errors():
            response = await self._client.aio.models.generate_content(**_to_params(request))
        return _to_completion(request.model, [response])

    async def stream(self, request: LLMRequest) -> AsyncIterator[StreamEvent]:
        chunks: list[types.GenerateContentResponse] = []
        with _translate_errors():
            stream = await self._client.aio.models.generate_content_stream(**_to_params(request))
            async for chunk in stream:
                chunks.append(chunk)
                if text := _text(_parts(chunk)):
                    yield TextDelta(text)
        yield _to_completion(request.model, chunks)

    async def list_models(self) -> list[str]:
        with _translate_errors():
            return sorted(
                [
                    model.name.removeprefix("models/")
                    async for model in await self._client.aio.models.list()
                    if model.name and "generateContent" in (model.supported_actions or ())
                ]
            )

    async def close(self) -> None:
        await self._client.aio.aclose()


def _to_params(request: LLMRequest) -> dict[str, Any]:
    config = types.GenerateContentConfig(
        system_instruction=request.system or None,
        max_output_tokens=request.max_tokens,
        # The app runs the tools itself.
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
    )
    if request.effort:
        config.thinking_config = types.ThinkingConfig(
            thinking_level=THINKING_LEVELS[request.effort]
        )
    if request.tools:
        config.tools = [
            types.Tool(
                function_declarations=[
                    types.FunctionDeclaration(
                        name=t.name, description=t.description, parameters_json_schema=t.parameters
                    )
                    for t in request.tools
                ]
            )
        ]
    if request.output_type:
        config.response_mime_type = "application/json"
        config.response_json_schema = request.output_type.model_json_schema()
    return {"model": request.model, "contents": _to_contents(request.messages), "config": config}


def _to_contents(messages: Sequence[Message]) -> list[types.Content]:
    contents: list[types.Content] = []
    gemini_call_ids: set[str] = set()
    previous: Message | None = None
    for message in messages:
        match message:
            case UserMessage(text):
                contents.append(types.Content(role="user", parts=[types.Part(text=text)]))
            case AssistantMessage(native=NativeTurn(provider=GeminiProvider.id, payload=raw)):
                content = types.Content.model_validate_json(raw)
                contents.append(content)
                for part in content.parts or ():
                    if part.function_call and part.function_call.id:
                        gemini_call_ids.add(part.function_call.id)
            case AssistantMessage(text, tool_calls):
                parts = [types.Part(text=text)] if text else []
                parts += [
                    types.Part(function_call=types.FunctionCall(name=c.name, args=c.arguments))
                    for c in tool_calls
                ]
                contents.append(types.Content(role="model", parts=parts))
            case ToolResult():
                key = "error" if message.is_error else "result"
                part = types.Part(
                    function_response=types.FunctionResponse(
                        # Other providers' IDs, and ones we made up, mean nothing to Gemini.
                        id=message.call_id if message.call_id in gemini_call_ids else None,
                        name=message.name,
                        response={key: message.content},
                    )
                )
                last_parts = contents[-1].parts if isinstance(previous, ToolResult) else None
                if last_parts is not None:
                    last_parts.append(part)
                else:
                    contents.append(types.Content(role="user", parts=[part]))
        previous = message
    return contents


def _parts(response: types.GenerateContentResponse) -> list[types.Part]:
    if not response.candidates or not response.candidates[0].content:
        return []
    return response.candidates[0].content.parts or []


def _text(parts: list[types.Part]) -> str:
    return "".join(part.text for part in parts if part.text and not part.thought)


def _to_completion(model: str, responses: list[types.GenerateContentResponse]) -> Completion:
    """Combine one response, or all the chunks of a streamed one."""
    if not responses:
        raise LLMError(ErrorKind.PROVIDER_ERROR, "Gemini sent an empty reply.")
    parts = [part for response in responses for part in _parts(response)]
    last = responses[-1]
    finish = last.candidates[0].finish_reason if last.candidates else None
    calls = tuple(
        ToolCall(call.id or f"call_{index}", call.name or "", call.args or {})
        for index, call in enumerate(p.function_call for p in parts if p.function_call)
    )
    blocked = last.prompt_feedback and last.prompt_feedback.block_reason
    if blocked or finish in REFUSALS:
        stop = StopReason.REFUSED
    elif finish is types.FinishReason.MAX_TOKENS:
        stop = StopReason.MAX_TOKENS
    elif not last.candidates:
        raise LLMError(ErrorKind.PROVIDER_ERROR, "Gemini sent an empty reply.")
    else:  # a reply can be empty, such as when a model has nothing to add after using tools
        stop = StopReason.TOOL_CALLS if calls else StopReason.DONE

    usage = last.usage_metadata or types.GenerateContentResponseUsageMetadata()
    raw = types.Content(role="model", parts=parts).model_dump_json(exclude_none=True)
    return Completion(
        message=AssistantMessage(_text(parts), calls, NativeTurn(GeminiProvider.id, raw)),
        stop_reason=stop,
        model=last.model_version or model,
        usage=Usage(
            input_tokens=usage.prompt_token_count or 0,
            # Thinking is billed as output but counted separately.
            output_tokens=(usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0),
            cache_read_tokens=usage.cached_content_token_count or 0,
        ),
    )


@contextmanager
def _translate_errors() -> Iterator[None]:
    try:
        yield
    except errors.APIError as error:
        kind = kind_for_status(error.code)
        if "API key not valid" in (error.message or ""):
            kind = ErrorKind.AUTHENTICATION  # reported as a plain 400
        raise LLMError(kind, f"Gemini: {error.message or f'HTTP {error.code}'}") from error
    except httpx2.HTTPError as error:
        raise LLMError(
            ErrorKind.UNREACHABLE, "Can't reach Gemini. Check your internet connection."
        ) from error
