"""One shared suite that every provider adapter must pass.

The scripted replies follow each API's documented format. They are written by hand, not
recorded, so they prove our translation but not that a live service agrees.
"""

import json
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from typing import Any, Literal

import anyio
import pytest
from pydantic import BaseModel, Field

from coach.llm.adapters.anthropic import AnthropicProvider
from coach.llm.adapters.gemini import GeminiProvider
from coach.llm.adapters.ollama import OllamaProvider
from coach.llm.adapters.openai_compatible import OpenAICompatibleProvider
from coach.llm.base import (
    AssistantMessage,
    Completion,
    ErrorKind,
    LLMError,
    LLMProvider,
    LLMRequest,
    StopReason,
    TextDelta,
    ToolCall,
    ToolResult,
    ToolSpec,
    UserMessage,
)
from tests.fake_server import FakeServer, Reply, ndjson, sse

pytestmark = pytest.mark.anyio

TOOL = ToolSpec(
    "coach_get_due_reviews",
    "Words to review now",
    {"type": "object", "properties": {"limit": {"type": "integer"}}, "required": ["limit"]},
)


class Card(BaseModel):
    word: str = Field(min_length=1)
    gender: Literal["m", "f"]


# --- Anthropic -----------------------------------------------------------------------------


def anthropic_reply(content: list[dict], stop: str = "end_turn") -> Reply:
    return Reply(
        {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": "test-model-served",
            "content": content,
            "stop_reason": stop,
            "stop_sequence": None,
            "usage": {
                "input_tokens": 10,
                "cache_read_input_tokens": 80,
                "cache_creation_input_tokens": 10,
                "output_tokens": 20,
            },
        }
    )


def anthropic_stream(*texts: str) -> Reply:
    message = json.loads(anthropic_reply([]).encode()) | {"stop_reason": None}
    deltas = [
        (
            "content_block_delta",
            {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": t}},
        )
        for t in texts
    ]
    return sse(
        ("message_start", {"type": "message_start", "message": message}),
        (
            "content_block_start",
            {
                "type": "content_block_start",
                "index": 0,
                "content_block": {"type": "text", "text": ""},
            },
        ),
        *deltas,
        ("content_block_stop", {"type": "content_block_stop", "index": 0}),
        (
            "message_delta",
            {
                "type": "message_delta",
                "delta": {"stop_reason": "end_turn", "stop_sequence": None},
                "usage": {"output_tokens": 20},
            },
        ),
        ("message_stop", {"type": "message_stop"}),
    )


# --- OpenAI --------------------------------------------------------------------------------


def openai_reply(message: dict, finish: str = "stop") -> Reply:
    return Reply(
        {
            "id": "chatcmpl-1",
            "object": "chat.completion",
            "created": 1,
            "model": "test-model-served",
            "choices": [
                {
                    "index": 0,
                    "finish_reason": finish,
                    "message": {"role": "assistant", "content": None} | message,
                }
            ],
            "usage": {
                "prompt_tokens": 100,
                "completion_tokens": 20,
                "total_tokens": 120,
                "prompt_tokens_details": {"cached_tokens": 80},
            },
        }
    )


def openai_stream(*texts: str) -> Reply:
    def chunk(choices: list, **extra: Any) -> tuple[None, dict]:
        return None, {
            "id": "c",
            "object": "chat.completion.chunk",
            "created": 1,
            "model": "test-model-served",
            "choices": choices,
        } | extra

    usage = {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120}
    return sse(
        *(chunk([{"index": 0, "delta": {"content": t}, "finish_reason": None}]) for t in texts),
        chunk([{"index": 0, "delta": {}, "finish_reason": "stop"}]),
        chunk([], usage=usage),
        (None, "[DONE]"),
    )


# --- Gemini --------------------------------------------------------------------------------


def gemini_body(parts: list[dict], finish: str | None = "STOP") -> dict:
    return {
        "candidates": [
            {"index": 0, "content": {"role": "model", "parts": parts}, "finishReason": finish}
        ],
        "modelVersion": "test-model-served",
        "usageMetadata": {
            "promptTokenCount": 100,
            "cachedContentTokenCount": 80,
            "candidatesTokenCount": 15,
            "thoughtsTokenCount": 5,
        },
    }


# --- Ollama --------------------------------------------------------------------------------


def ollama_body(message: dict, done_reason: str | None = "stop") -> dict:
    return {
        "model": "test-model-served",
        "message": {"role": "assistant", "content": ""} | message,
        "done": done_reason is not None,
        "done_reason": done_reason,
        "prompt_eval_count": 100,
        "eval_count": 20,
    }


# --- The shared suite ----------------------------------------------------------------------


@dataclass
class Case:
    """How one provider phrases each situation."""

    id: str
    connect: Callable[[str], LLMProvider]
    chat_path: str
    text: Callable[[str], Reply]
    tool_calls: Reply
    cut_off: Reply
    refused: Reply | None
    stream_path: str
    stream: Reply
    error: Callable[[str], Any]
    models: tuple[str, Reply]
    reports_cache: bool = True


def gemini_connect(url: str) -> LLMProvider:
    return GeminiProvider("test-key", url, retry_delay=0)


ARGS = {"limit": 5}
GEMINI_PATH = "/v1/models/test-model"
OPENAI_CALL = {
    "id": "call_a",
    "type": "function",
    "function": {"name": TOOL.name, "arguments": json.dumps(ARGS)},
}

CASES = [
    Case(
        id="anthropic",
        connect=lambda url: AnthropicProvider("test-key", url),
        chat_path="/v1/messages",
        text=lambda text: anthropic_reply([{"type": "text", "text": text}]),
        tool_calls=anthropic_reply(
            [
                {"type": "thinking", "thinking": "", "signature": "c2ln"},
                {"type": "tool_use", "id": "call_a", "name": TOOL.name, "input": ARGS},
            ],
            "tool_use",
        ),
        cut_off=anthropic_reply([{"type": "text", "text": "La ca"}], "max_tokens"),
        refused=anthropic_reply([], "refusal"),
        stream_path="/v1/messages",
        stream=anthropic_stream("Hola, ", "¿qué tal?"),
        error=lambda message: {"type": "error", "error": {"type": "x", "message": message}},
        models=(
            "/v1/models",
            Reply(
                {
                    "data": [
                        {
                            "type": "model",
                            "id": "test-model",
                            "display_name": "Test",
                            "created_at": "2026-01-01T00:00:00Z",
                        }
                    ],
                    "has_more": False,
                    "first_id": "test-model",
                    "last_id": "test-model",
                }
            ),
        ),
    ),
    Case(
        id="openai",
        connect=lambda url: OpenAICompatibleProvider("openai", "OpenAI", "test-key", url + "/v1"),
        chat_path="/v1/chat/completions",
        text=lambda text: openai_reply({"content": text}),
        tool_calls=openai_reply({"tool_calls": [OPENAI_CALL]}, "tool_calls"),
        cut_off=openai_reply({"content": "La ca"}, "length"),
        refused=openai_reply({"refusal": "I can't help with that."}),
        stream_path="/v1/chat/completions",
        stream=openai_stream("Hola, ", "¿qué tal?"),
        error=lambda message: {"error": {"message": message, "type": "x", "code": None}},
        models=(
            "/v1/models",
            Reply(
                {
                    "object": "list",
                    "data": [
                        {"id": "test-model", "object": "model", "created": 1, "owned_by": "x"}
                    ],
                }
            ),
        ),
    ),
    Case(
        id="gemini",
        connect=gemini_connect,
        chat_path=f"{GEMINI_PATH}:generateContent",
        text=lambda text: Reply(gemini_body([{"text": text}])),
        tool_calls=Reply(
            gemini_body(
                [
                    {
                        "functionCall": {"id": "call_a", "name": TOOL.name, "args": ARGS},
                        "thoughtSignature": "c2ln",
                    }
                ]
            )
        ),
        cut_off=Reply(gemini_body([{"text": "La ca"}], "MAX_TOKENS")),
        refused=Reply(gemini_body([], "SAFETY")),
        stream_path=f"{GEMINI_PATH}:streamGenerateContent",
        stream=sse(
            (None, gemini_body([{"text": "Hola, "}], None)),
            (None, gemini_body([{"text": "¿qué tal?"}])),
        ),
        error=lambda message: {"error": {"code": 400, "message": message, "status": "X"}},
        models=(
            "/v1/models",
            Reply(
                {
                    "models": [
                        {
                            "name": "models/test-model",
                            "supportedGenerationMethods": ["generateContent"],
                        },
                        {"name": "models/embed", "supportedGenerationMethods": ["embedContent"]},
                    ]
                }
            ),
        ),
    ),
    Case(
        id="ollama",
        connect=lambda url: OllamaProvider(url, 8192),
        chat_path="/api/chat",
        text=lambda text: Reply(ollama_body({"content": text})),
        tool_calls=Reply(
            ollama_body(
                {
                    "tool_calls": [
                        {"id": "call_a", "function": {"name": TOOL.name, "arguments": ARGS}}
                    ]
                }
            )
        ),
        cut_off=Reply(ollama_body({"content": "La ca"}, "length")),
        refused=None,  # local models have no separate refusal signal
        stream_path="/api/chat",
        stream=ndjson(
            ollama_body({"content": "Hola, "}, None),
            ollama_body({"content": "¿qué tal?"}, None),
            ollama_body({}),
        ),
        error=lambda message: {"error": message},
        models=(
            "/api/tags",
            Reply(
                {
                    "models": [
                        {
                            "name": "test-model",
                            "size": 3_000_000_000,
                            "capabilities": ["completion", "tools", "thinking"],
                        }
                    ]
                }
            ),
        ),
        reports_cache=False,
    ),
]


@pytest.fixture(params=CASES, ids=lambda case: case.id)
def case(request: pytest.FixtureRequest) -> Case:
    return request.param


@pytest.fixture
def provider(case: Case, server: FakeServer) -> LLMProvider:
    server.on(case.models[0], case.models[1])
    return case.connect(server.url)


def ask(text: str = "Hola", **options: Any) -> LLMRequest:
    return LLMRequest("test-model", [UserMessage(text)], **options)


async def test_text_reply(case: Case, provider: LLMProvider, server: FakeServer):
    server.on(case.chat_path, case.text("La casa es grande."))
    completion = await provider.complete(ask("¿Cómo es la casa?", system="Be brief."))

    assert completion.message.text == "La casa es grande."
    assert completion.stop_reason is StopReason.DONE
    assert completion.model == "test-model-served"
    assert (completion.usage.input_tokens, completion.usage.output_tokens) == (100, 20)
    assert completion.usage.cache_read_tokens == (80 if case.reports_cache else 0)
    [body] = server.bodies(case.chat_path)
    sent = json.dumps(body, ensure_ascii=False)
    assert "¿Cómo es la casa?" in sent and "Be brief." in sent


async def test_schema_is_sent_to_the_provider(
    case: Case, provider: LLMProvider, server: FakeServer
):
    server.on(case.chat_path, case.text('{"word": "casa", "gender": "f"}'))
    completion = await provider.complete(ask(output_type=Card))

    assert Card.model_validate_json(completion.message.text).word == "casa"
    sent = json.dumps(server.bodies(case.chat_path))
    assert '"gender"' in sent and '"enum": ["m", "f"]' in sent


async def test_tool_loop(case: Case, provider: LLMProvider, server: FakeServer):
    server.on(case.chat_path, case.tool_calls, case.text("Review casa."))
    request = ask("What should I review?", tools=[TOOL])
    first = await provider.complete(request)
    assert first.stop_reason is StopReason.TOOL_CALLS
    assert first.message.tool_calls == (ToolCall("call_a", TOOL.name, ARGS),)

    result = ToolResult("call_a", TOOL.name, '["casa"]')
    second = await provider.complete(
        LLMRequest("test-model", [*request.messages, first.message, result], tools=[TOOL])
    )
    assert second.message.text == "Review casa."
    sent = json.dumps(server.bodies(case.chat_path)[1])
    assert '[\\"casa\\"]' in sent
    if case.id in ("anthropic", "gemini"):
        assert "c2ln" in sent, "signed reasoning must be sent back unchanged"
    if case.id != "ollama":  # which matches results to calls by name
        assert sent.count("call_a") == 2, "the result must point back to its call"


async def test_history_from_another_provider_is_accepted(
    case: Case, provider: LLMProvider, server: FakeServer
):
    """Switching an agent's model must not break a conversation in progress."""
    server.on(case.chat_path, case.text("ok"))
    call = ToolCall("call_x", TOOL.name, ARGS)
    history = [
        UserMessage("Hola"),
        AssistantMessage("Let me look.", (call,)),
        ToolResult("call_x", TOOL.name, "timeout", is_error=True),
    ]
    await provider.complete(LLMRequest("test-model", history, tools=[TOOL]))
    sent = json.dumps(server.bodies(case.chat_path))
    assert "Let me look." in sent and TOOL.name in sent and "timeout" in sent


async def test_cut_off_and_refused_replies_are_flagged(
    case: Case, provider: LLMProvider, server: FakeServer
):
    server.on(case.chat_path, case.cut_off)
    assert (await provider.complete(ask())).stop_reason is StopReason.MAX_TOKENS
    if case.refused:
        server.on(case.chat_path, case.refused)
        assert (await provider.complete(ask())).stop_reason is StopReason.REFUSED


async def test_streaming(case: Case, provider: LLMProvider, server: FakeServer):
    server.on(case.stream_path, case.stream)
    events = [event async for event in provider.stream(ask())]
    assert [e.text for e in events if isinstance(e, TextDelta)] == ["Hola, ", "¿qué tal?"]
    final = events[-1]
    assert isinstance(final, Completion)
    assert final.message.text == "Hola, ¿qué tal?"
    assert final.stop_reason is StopReason.DONE
    assert final.usage.output_tokens == 20


@pytest.mark.parametrize(
    ("status", "kind"),
    [
        (400, ErrorKind.BAD_REQUEST),
        (401, ErrorKind.AUTHENTICATION),
        (404, ErrorKind.MODEL_NOT_FOUND),
        (429, ErrorKind.RATE_LIMITED),
        (500, ErrorKind.PROVIDER_ERROR),
    ],
)
async def test_errors_are_translated(
    case: Case, provider: LLMProvider, server: FakeServer, status: int, kind: ErrorKind
):
    server.on(case.chat_path, Reply(case.error("something broke"), status))
    server.on(case.stream_path, Reply(case.error("something broke"), status))
    with pytest.raises(LLMError, match="something broke") as caught:
        await provider.complete(ask())
    assert caught.value.kind is kind
    with pytest.raises(LLMError) as caught:
        _ = [event async for event in provider.stream(ask())]
    assert caught.value.kind is kind


async def test_unreachable_server():
    # All at once, because Windows takes seconds to refuse each connection.
    kinds = {}

    async def attempt(case: Case) -> None:
        with pytest.raises(LLMError) as caught:
            await case.connect("http://127.0.0.1:9").complete(ask())
        kinds[case.id] = caught.value.kind

    async with anyio.create_task_group() as group:
        for case in CASES:
            group.start_soon(attempt, case)
    assert kinds == {case.id: ErrorKind.UNREACHABLE for case in CASES}


async def test_model_list(provider: LLMProvider):
    assert await provider.list_models() == ["test-model"]


# --- Provider specifics --------------------------------------------------------------------


async def test_claude_opus_gets_effort_and_fallbacks_but_never_a_forced_tool(server: FakeServer):
    server.on("/v1/messages", anthropic_reply([{"type": "text", "text": "ok"}]))
    provider = AnthropicProvider("test-key", server.url)
    for model in ("claude-opus-5-5", "claude-haiku-4-5"):
        await provider.complete(
            LLMRequest(model, [UserMessage("Hi")], tools=[TOOL], effort="medium")
        )
    opus, old_haiku = server.bodies("/v1/messages")
    assert opus["output_config"] == {"effort": "medium"}
    assert opus["fallbacks"] == "default"
    assert "tool_choice" not in opus and "temperature" not in opus
    assert "output_config" not in old_haiku and "fallbacks" not in old_haiku


async def test_parallel_tool_results_go_to_claude_in_one_message(server: FakeServer):
    server.on("/v1/messages", anthropic_reply([{"type": "text", "text": "ok"}]))
    calls = (ToolCall("a", TOOL.name, ARGS), ToolCall("b", TOOL.name, ARGS))
    results = [ToolResult("a", TOOL.name, "1"), ToolResult("b", TOOL.name, "2")]
    await AnthropicProvider("test-key", server.url).complete(
        LLMRequest("m", [UserMessage("Hi"), AssistantMessage("", calls), *results], tools=[TOOL])
    )
    [body] = server.bodies("/v1/messages")
    assert [block["tool_use_id"] for block in body["messages"][-1]["content"]] == ["a", "b"]


@pytest.mark.parametrize(
    ("entry", "local"),
    [
        ({"name": "m:latest", "size": 3_000_000_000}, True),
        ({"name": "m:latest", "size": 317, "remote_host": "https://ollama.com"}, False),
        ({"name": "m:latest", "size": 317}, False),
        ({"name": "other:latest", "size": 3_000_000_000}, False),
    ],
    ids=["installed", "cloud", "placeholder", "missing"],
)
async def test_ollama_only_claims_models_that_really_run_here(
    server: FakeServer, entry: dict, local: bool
):
    server.on("/api/tags", Reply({"models": [entry]}))
    assert await OllamaProvider(server.url, 8192).runs_locally("m") is local


async def test_a_remote_ollama_server_is_not_local():
    assert not await OllamaProvider("http://192.168.1.20:11434", 8192).runs_locally("m")


async def test_ollama_thinks_only_when_asked(server: FakeServer):
    entry = {"name": "test-model:latest", "size": 10**9, "capabilities": ["thinking"]}
    server.on("/api/tags", Reply({"models": [entry]}))
    server.on("/api/chat", Reply(ollama_body({"content": "ok"})))
    provider = OllamaProvider(server.url, 8192)
    for effort in (None, "low", "high"):
        await provider.complete(ask(effort=effort))
    bodies = server.bodies("/api/chat")
    assert [body["think"] for body in bodies] == [False, False, True]
    assert [body["options"]["num_predict"] for body in bodies] == [2048, 2048, 8192]


async def test_gemini_reports_a_wrong_key_as_a_sign_in_problem(server: FakeServer):
    path = f"{GEMINI_PATH}:generateContent"
    error = {"error": {"code": 400, "message": "API key not valid.", "status": "INVALID_ARGUMENT"}}
    server.on(path, Reply(error, 400))
    with pytest.raises(LLMError) as caught:
        await GeminiProvider("bad", server.url).complete(ask())
    assert caught.value.kind is ErrorKind.AUTHENTICATION


@pytest.mark.parametrize(("status", "tries"), [(503, 2), (429, 1)])
async def test_gemini_retries_when_busy_but_not_when_over_quota(
    server: FakeServer, status: int, tries: int
):
    path = f"{GEMINI_PATH}:generateContent"
    server.on(
        path, Reply({"error": {"message": "wait"}}, status), Reply(gemini_body([{"text": "ok"}]))
    )
    with suppress(LLMError):
        await gemini_connect(server.url).complete(ask())
    assert len(server.bodies(path)) == tries


async def test_gemini_may_have_nothing_to_add(server: FakeServer):
    provider = GeminiProvider("key", server.url)
    path = f"{GEMINI_PATH}:generateContent"
    server.on(path, Reply({"candidates": [{"finishReason": "STOP"}], "modelVersion": "m"}))
    completion = await provider.complete(ask())
    assert (completion.message.text, completion.stop_reason) == ("", StopReason.DONE)
    server.on(path, Reply({"modelVersion": "m"}))
    with pytest.raises(LLMError, match="empty reply"):
        await provider.complete(ask())
