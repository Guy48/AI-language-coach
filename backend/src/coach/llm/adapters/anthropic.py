"""Claude models through the Anthropic API."""

from collections.abc import AsyncIterator, Iterator, Sequence
from contextlib import contextmanager
from typing import Any

import anthropic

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

# These models can decline harmless requests by mistake. With fallbacks on, Anthropic retries
# the same request on another Claude model within the same call.
FALLBACK_MODELS = {
    "claude-fable-5-2",
    "claude-fable-5-1",
    "claude-opus-5-5",
    "claude-opus-5",
    "claude-sonnet-5-5",
}
FALLBACK_BETA = "server-side-fallback-2026-07-01"

# Older models reject the effort setting.
NO_EFFORT_PREFIXES = ("claude-haiku-4", "claude-sonnet-4-5", "claude-sonnet-4-2", "claude-3")

STOP_REASONS = {
    "tool_use": StopReason.TOOL_CALLS,
    "max_tokens": StopReason.MAX_TOKENS,
    "model_context_window_exceeded": StopReason.MAX_TOKENS,
    "refusal": StopReason.REFUSED,
}


class AnthropicProvider:
    id = "anthropic"

    def __init__(self, api_key: str | None = None, base_url: str | None = None):
        # Without a key, the SDK looks for environment variables and an `ant auth login` sign-in.
        with _translate_errors():
            self._client = anthropic.AsyncAnthropic(api_key=api_key, base_url=base_url)

    @classmethod
    def is_signed_in(cls) -> bool:
        """Whether the SDK can connect without a key from us."""
        try:
            client = cls()._client
        except LLMError:
            return False  # there is a sign-in, but it's broken
        return bool(client.api_key or client.auth_token or client.credentials)

    async def capabilities(self, model: str) -> Capabilities:
        return Capabilities()

    async def runs_locally(self, model: str) -> bool:
        return False

    async def complete(self, request: LLMRequest) -> Completion:
        with _translate_errors():
            response = await self._client.beta.messages.create(**_to_params(request))
        return _to_completion(response)

    async def stream(self, request: LLMRequest) -> AsyncIterator[StreamEvent]:
        with _translate_errors():
            async with self._client.beta.messages.stream(**_to_params(request)) as stream:
                async for text in stream.text_stream:
                    yield TextDelta(text)
                yield _to_completion(await stream.get_final_message())

    async def list_models(self) -> list[str]:
        with _translate_errors():
            return [model.id async for model in self._client.models.list()]

    async def close(self) -> None:
        await self._client.close()


def _to_params(request: LLMRequest) -> dict[str, Any]:
    params: dict[str, Any] = {
        "model": request.model,
        "max_tokens": request.max_tokens,
        "messages": _to_messages(request.messages),
    }
    if request.system:
        params["system"] = request.system
    if request.tools:
        params["tools"] = [
            {"name": t.name, "description": t.description, "input_schema": t.parameters}
            for t in request.tools
        ]
        # A tool loop resends the whole conversation every step, so caching pays for itself.
        params["cache_control"] = {"type": "ephemeral"}

    output_config: dict[str, Any] = {}
    if request.effort and not request.model.startswith(NO_EFFORT_PREFIXES):
        output_config["effort"] = request.effort
    if request.output_type:
        schema = anthropic.transform_schema(request.output_type)
        output_config["format"] = {"type": "json_schema", "schema": schema}
    if output_config:
        params["output_config"] = output_config

    if request.model in FALLBACK_MODELS:
        params["betas"] = [FALLBACK_BETA]
        params["fallbacks"] = "default"
    return params


def _to_messages(messages: Sequence[Message]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    previous: Message | None = None
    for message in messages:
        match message:
            case UserMessage(text):
                result.append({"role": "user", "content": text})
            case AssistantMessage(native=NativeTurn(provider=AnthropicProvider.id, payload=blocks)):
                result.append({"role": "assistant", "content": blocks})
            case AssistantMessage(text, tool_calls):
                blocks = [{"type": "text", "text": text}] if text else []
                blocks += [
                    {"type": "tool_use", "id": c.id, "name": c.name, "input": c.arguments}
                    for c in tool_calls
                ]
                result.append({"role": "assistant", "content": blocks})
            case ToolResult():
                block = {
                    "type": "tool_result",
                    "tool_use_id": message.call_id,
                    "content": message.content,
                    "is_error": message.is_error,
                }
                # Results of calls made together must come back together in one message.
                if isinstance(previous, ToolResult):
                    result[-1]["content"].append(block)
                else:
                    result.append({"role": "user", "content": [block]})
        previous = message
    return result


def _to_completion(response: Any) -> Completion:
    usage = response.usage
    cache_read = usage.cache_read_input_tokens or 0
    cache_write = usage.cache_creation_input_tokens or 0
    return Completion(
        message=AssistantMessage(
            text="".join(b.text for b in response.content if b.type == "text"),
            tool_calls=tuple(
                ToolCall(b.id, b.name, dict(b.input))
                for b in response.content
                if b.type == "tool_use"
            ),
            native=NativeTurn(AnthropicProvider.id, [b.to_dict() for b in response.content]),
        ),
        stop_reason=STOP_REASONS.get(response.stop_reason, StopReason.DONE),
        model=response.model,
        usage=Usage(
            # Anthropic counts cached tokens separately from `input_tokens`.
            input_tokens=usage.input_tokens + cache_read + cache_write,
            output_tokens=usage.output_tokens,
            cache_read_tokens=cache_read,
            cache_write_tokens=cache_write,
        ),
    )


@contextmanager
def _translate_errors() -> Iterator[None]:
    try:
        yield
    except anthropic.APIStatusError as error:
        raise LLMError(kind_for_status(error.status_code), f"Anthropic: {error.message}") from error
    except anthropic.APIConnectionError as error:
        raise LLMError(
            ErrorKind.UNREACHABLE, "Can't reach Anthropic. Check your internet connection."
        ) from error
    except anthropic.AnthropicError as error:
        # Raised before any request is sent, when the sign-in is missing or broken.
        raise LLMError(ErrorKind.NOT_CONFIGURED, f"Anthropic: {error}") from error
