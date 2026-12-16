"""Models running on this machine through Ollama.

This calls Ollama's HTTP API directly because its Python package hides `remote_host`, the
field that shows a listed model actually runs in Ollama's cloud.
"""

import json
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from typing import Any

import httpx2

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

# A model running on a CPU can take minutes to read a long prompt. Connecting can be slow too,
# while a model that barely fits is loading. If Ollama isn't running, it fails right away.
TIMEOUT = httpx2.Timeout(600, connect=30)
# Cloud models are listed with a placeholder of a few hundred bytes instead of weights.
SMALLEST_REAL_MODEL_BYTES = 1_000_000
# Small models sometimes repeat themselves forever. At CPU speed this is already minutes.
MAX_REPLY_TOKENS = 2048


class OllamaProvider:
    id = "ollama"

    def __init__(self, base_url: str, context_tokens: int):
        self._base_url = base_url
        self._context_tokens = context_tokens
        self._client = httpx2.AsyncClient(base_url=base_url, timeout=TIMEOUT)

    async def capabilities(self, model: str) -> Capabilities:
        entry = await self._find(model)
        return Capabilities(
            tools="tools" in (entry or {}).get("capabilities", ()), schema_in_prompt=True
        )

    async def runs_locally(self, model: str) -> bool:
        if not is_this_machine(self._base_url):
            return False
        entry = await self._find(model)
        return (
            entry is not None
            and not entry.get("remote_host")
            and not entry.get("remote_model")
            and entry.get("size", 0) >= SMALLEST_REAL_MODEL_BYTES
        )

    async def complete(self, request: LLMRequest) -> Completion:
        with _translate_errors():
            response = await self._client.post(
                "/api/chat", json=await self._to_body(request, stream=False)
            )
            response.raise_for_status()
            reply = response.json()
        message = reply["message"]
        calls = tuple(
            ToolCall(
                id=call.get("id") or f"call_{index}",
                name=call["function"]["name"],
                arguments=call["function"].get("arguments") or {},
            )
            for index, call in enumerate(message.get("tool_calls") or ())
        )
        return _to_completion(reply, message.get("content", ""), calls)

    async def stream(self, request: LLMRequest) -> AsyncIterator[StreamEvent]:
        text = ""
        with _translate_errors():
            body = await self._to_body(request, stream=True)
            async with self._client.stream("POST", "/api/chat", json=body) as response:
                if response.is_error:
                    await response.aread()
                    response.raise_for_status()
                async for line in response.aiter_lines():
                    chunk = json.loads(line)
                    if "error" in chunk:
                        raise LLMError(ErrorKind.PROVIDER_ERROR, f"Ollama: {chunk['error']}")
                    if piece := chunk["message"].get("content"):
                        text += piece
                        yield TextDelta(piece)
                    if chunk["done"]:
                        yield _to_completion(chunk, text, ())
                        return
            raise LLMError(ErrorKind.PROVIDER_ERROR, "Ollama stopped before finishing its reply.")

    async def list_models(self) -> list[str]:
        return sorted(entry["name"] for entry in await self._installed())

    async def close(self) -> None:
        await self._client.aclose()

    async def _installed(self) -> list[dict[str, Any]]:
        with _translate_errors():
            response = await self._client.get("/api/tags")
            response.raise_for_status()
            return response.json()["models"]

    async def _find(self, model: str) -> dict[str, Any] | None:
        name = model if ":" in model else f"{model}:latest"
        return next((entry for entry in await self._installed() if entry["name"] == name), None)

    async def _to_body(self, request: LLMRequest, stream: bool) -> dict[str, Any]:
        messages = [_to_message(message) for message in request.messages]
        if request.system:
            messages.insert(0, {"role": "system", "content": request.system})
        body: dict[str, Any] = {
            "model": request.model,
            "messages": messages,
            "stream": stream,
            # Fail on a prompt that doesn't fit, rather than quietly dropping its beginning.
            "truncate": False,
            "options": {
                "num_ctx": self._context_tokens,
                "num_predict": min(request.max_tokens, MAX_REPLY_TOKENS),
            },
        }
        entry = await self._find(request.model)
        if entry and "thinking" in entry.get("capabilities", ()):
            # On a CPU, thinking turns a reply of seconds into one of minutes.
            body["think"] = request.effort in ("medium", "high")
            if body["think"]:  # thinking counts towards the limit
                body["options"]["num_predict"] = min(request.max_tokens, self._context_tokens)
        if request.tools:
            body["tools"] = [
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
        if request.output_type:
            body["format"] = request.output_type.model_json_schema()
        return body


def _to_message(message: Message) -> dict[str, Any]:
    match message:
        case UserMessage(text):
            return {"role": "user", "content": text}
        case ToolResult():
            content = f"Error: {message.content}" if message.is_error else message.content
            return {"role": "tool", "tool_name": message.name, "content": content}
        case AssistantMessage(text, tool_calls):
            result: dict[str, Any] = {"role": "assistant", "content": text}
            if tool_calls:
                result["tool_calls"] = [
                    {"function": {"name": call.name, "arguments": call.arguments}}
                    for call in tool_calls
                ]
            return result


def _to_completion(reply: dict[str, Any], text: str, calls: tuple[ToolCall, ...]) -> Completion:
    if reply.get("done_reason") == "length":
        stop = StopReason.MAX_TOKENS
    else:
        stop = StopReason.TOOL_CALLS if calls else StopReason.DONE
    return Completion(
        message=AssistantMessage(text, calls),
        stop_reason=stop,
        model=reply["model"],
        usage=Usage(reply.get("prompt_eval_count") or 0, reply.get("eval_count") or 0),
    )


@contextmanager
def _translate_errors() -> Iterator[None]:
    try:
        yield
    except httpx2.HTTPStatusError as error:
        try:
            detail = error.response.json()["error"]
        except (ValueError, KeyError, TypeError):
            detail = f"HTTP {error.response.status_code}"
        raise LLMError(kind_for_status(error.response.status_code), f"Ollama: {detail}") from error
    except httpx2.TimeoutException as error:
        raise LLMError(ErrorKind.UNREACHABLE, "Ollama took too long to answer.") from error
    except httpx2.TransportError as error:
        raise LLMError(
            ErrorKind.UNREACHABLE, "Can't reach Ollama. Check that it's running."
        ) from error
    except (ValueError, KeyError, TypeError) as error:
        raise LLMError(ErrorKind.PROVIDER_ERROR, "Ollama sent an unreadable reply.") from error
