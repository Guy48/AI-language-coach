"""OpenAI, and local servers that copy its Chat Completions API such as LM Studio."""

import json
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from typing import Any

import openai

from coach.llm.base import (
    AssistantMessage,
    Capabilities,
    Completion,
    ErrorKind,
    LLMError,
    LLMRequest,
    Message,
    StopReason,
    StreamEvent,
    TextDelta,
    ToolCall,
    ToolResult,
    Usage,
    UserMessage,
    is_this_machine,
    kind_for_status,
)

STOP_REASONS = {
    "tool_calls": StopReason.TOOL_CALLS,
    "length": StopReason.MAX_TOKENS,
    "content_filter": StopReason.REFUSED,
}


class OpenAICompatibleProvider:
    def __init__(self, id: str, label: str, api_key: str, base_url: str | None = None):
        self.id = id
        self._label = label
        self._base_url = base_url
        self._client = openai.AsyncOpenAI(api_key=api_key, base_url=base_url)

    async def capabilities(self, model: str) -> Capabilities:
        return Capabilities(schema_in_prompt=self._base_url is not None)

    async def runs_locally(self, model: str) -> bool:
        return self._base_url is not None and is_this_machine(self._base_url)

    async def complete(self, request: LLMRequest) -> Completion:
        with self._translate_errors():
            response = await self._client.chat.completions.create(**self._to_params(request))
        if not response.choices:
            raise LLMError(ErrorKind.PROVIDER_ERROR, f"{self._label} sent an empty reply.")
        choice = response.choices[0]
        calls = tuple(self._to_tool_call(call) for call in choice.message.tool_calls or ())
        stop = STOP_REASONS.get(choice.finish_reason, StopReason.DONE)
        if choice.message.refusal:
            stop = StopReason.REFUSED
        elif calls and stop is StopReason.DONE:
            stop = StopReason.TOOL_CALLS  # some local servers report a plain stop here
        return Completion(
            message=AssistantMessage(choice.message.content or "", calls),
            stop_reason=stop,
            model=response.model,
            usage=_to_usage(response.usage),
        )

    async def stream(self, request: LLMRequest) -> AsyncIterator[StreamEvent]:
        text, stop, model, usage = "", StopReason.DONE, request.model, Usage()
        with self._translate_errors():
            params = self._to_params(request) | {
                "stream": True,
                "stream_options": {"include_usage": True},
            }
            async for chunk in await self._client.chat.completions.create(**params):
                model = chunk.model or model
                if chunk.usage:
                    usage = _to_usage(chunk.usage)
                for choice in chunk.choices:
                    if choice.delta.content:
                        text += choice.delta.content
                        yield TextDelta(choice.delta.content)
                    if choice.delta.refusal:
                        stop = StopReason.REFUSED
                    elif choice.finish_reason:
                        stop = STOP_REASONS.get(choice.finish_reason, stop)
        yield Completion(AssistantMessage(text), stop, model, usage)

    async def list_models(self) -> list[str]:
        with self._translate_errors():
            return sorted([model.id async for model in self._client.models.list()])

    async def close(self) -> None:
        await self._client.close()

    def _to_params(self, request: LLMRequest) -> dict[str, Any]:
        messages: list[dict[str, Any]] = [_to_message(message) for message in request.messages]
        if request.system:
            messages.insert(0, {"role": "system", "content": request.system})
        # OpenAI's reasoning models reject the older name, and local servers only know that one.
        limit = "max_tokens" if self._base_url else "max_completion_tokens"
        params: dict[str, Any] = {
            "model": request.model,
            "messages": messages,
            limit: request.max_tokens,
        }
        if request.tools:
            params["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description,
                        "parameters": t.parameters,
                    },
                }
                for t in request.tools
            ]
        elif request.effort and self.id == "openai":
            # This endpoint doesn't accept the setting together with tools on every model.
            params["reasoning_effort"] = request.effort
        if request.output_type:
            function = openai.pydantic_function_tool(request.output_type)["function"]
            params["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": function["name"],
                    "strict": True,
                    "schema": function.get("parameters", {}),
                },
            }
        return params

    def _to_tool_call(self, call: Any) -> ToolCall:
        try:
            arguments = json.loads(call.function.arguments or "{}")
        except json.JSONDecodeError:
            arguments = None
        if not isinstance(arguments, dict):
            raise LLMError(
                ErrorKind.INVALID_OUTPUT, f"{self._label} sent unreadable tool arguments."
            )
        return ToolCall(call.id, call.function.name, arguments)

    @contextmanager
    def _translate_errors(self) -> Iterator[None]:
        try:
            yield
        except openai.APIStatusError as error:
            raise LLMError(
                kind_for_status(error.status_code), f"{self._label}: {error.message}"
            ) from error
        except openai.APIConnectionError as error:
            raise LLMError(
                ErrorKind.UNREACHABLE, f"Can't reach {self._label}. Check that it's running."
            ) from error
        except openai.APIError as error:
            raise LLMError(ErrorKind.PROVIDER_ERROR, f"{self._label}: {error.message}") from error


def _to_message(message: Message) -> dict[str, Any]:
    match message:
        case UserMessage(text):
            return {"role": "user", "content": text}
        case ToolResult():
            # There is no error flag here, so failures are marked in the text.
            content = f"Error: {message.content}" if message.is_error else message.content
            return {"role": "tool", "tool_call_id": message.call_id, "content": content}
        case AssistantMessage(text, tool_calls):
            result: dict[str, Any] = {"role": "assistant", "content": text}
            if tool_calls:
                result["tool_calls"] = [
                    {
                        "id": call.id,
                        "type": "function",
                        "function": {"name": call.name, "arguments": json.dumps(call.arguments)},
                    }
                    for call in tool_calls
                ]
            return result


def _to_usage(usage: Any) -> Usage:
    if usage is None:
        return Usage()
    details = usage.prompt_tokens_details
    return Usage(
        input_tokens=usage.prompt_tokens,
        output_tokens=usage.completion_tokens,
        cache_read_tokens=(details.cached_tokens or 0) if details else 0,
    )
