"""The same requests against real models: six small ones per provider.

Run with `uv run pytest -m live`, or add `-k gemini` for one provider. Providers without a key
are skipped. Gemini's free tier covers this, while Claude charges a few cents.
"""

import json
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from mcp import Client

from coach.config import Settings
from coach.context import AppContext, open_context
from coach.llm.base import (
    Completion,
    LLMError,
    StopReason,
    TextDelta,
    ToolResult,
    ToolSpec,
    UserMessage,
)
from coach.llm.check import check_model
from coach.llm.gateway import LLMGateway
from coach.llm.secrets import KeyringSecrets
from coach.mcp_server.server import create_server
from coach.services.model_settings import ModelChoice

pytestmark = [pytest.mark.anyio, pytest.mark.live]

CHOICES = [
    ModelChoice("ollama", "qwen3.5:2b"),
    ModelChoice("gemini", "gemini-3.5-flash-lite"),
    ModelChoice("anthropic", "claude-opus-5-5", "low"),
]

DUE_WORDS = ToolSpec(
    "coach_get_due_reviews",
    "List the Spanish words the learner should review now.",
    {
        "type": "object",
        "properties": {"limit": {"type": "integer", "description": "How many words to return"}},
        "required": ["limit"],
    },
)


@pytest.fixture(params=CHOICES, ids=lambda choice: choice.provider)
def choice(request: pytest.FixtureRequest) -> ModelChoice:
    return request.param


@pytest.fixture
async def gateway(choice: ModelChoice, tmp_path: Path) -> AsyncIterator[LLMGateway]:
    async with open_context(Settings(data_dir=tmp_path), KeyringSecrets()) as context:
        try:
            models = await context.registry.get(choice.provider).list_models()
        except LLMError as error:
            pytest.skip(str(error))
        if choice.model not in models:
            pytest.skip(f"{choice.model} isn't available")
        yield context.gateway


async def test_structured_request(gateway: LLMGateway, choice: ModelChoice):
    # Only the format matters here. A tiny local model can get the Spanish itself wrong, and
    # measuring that is what `coach eval` is for.
    result = await check_model(gateway, choice)
    assert result.card.spanish and result.card.example


async def test_tool_loop(gateway: LLMGateway, choice: ModelChoice):
    question = UserMessage("Which 2 Spanish words should I review? Use the tool to find out.")
    first = await gateway.complete("live-test", [question], tools=[DUE_WORDS], choice=choice)
    assert first.stop_reason is StopReason.TOOL_CALLS
    [call] = first.message.tool_calls
    assert (call.name, call.arguments) == (DUE_WORDS.name, {"limit": 2})

    result = ToolResult(call.id, call.name, '["murciélago", "cuchara"]')
    second = await gateway.complete(
        "live-test", [question, first.message, result], tools=[DUE_WORDS], choice=choice
    )
    assert "murciélago" in second.message.text.lower()


async def test_streaming(gateway: LLMGateway, choice: ModelChoice):
    prompt = [UserMessage("Count from uno to cinco in Spanish. Reply with only the words.")]
    events = [event async for event in gateway.stream("live-test", prompt, choice=choice)]
    pieces = [event.text for event in events if isinstance(event, TextDelta)]
    assert len(pieces) > 1
    final = events[-1]
    assert isinstance(final, Completion)
    assert "".join(pieces) == final.message.text
    assert "cinco" in final.message.text.lower()


async def test_using_our_mcp_tools(gateway: LLMGateway, choice: ModelChoice, context: AppContext):
    """A real model reads our tool definitions, picks one and uses what it returns."""
    async with Client(create_server(context, 1)) as client:
        tools = [
            ToolSpec(tool.name, tool.description or "", tool.input_schema)
            for tool in (await client.list_tools()).tools
        ]
        question = UserMessage("Look up what the Esperanto (eo) word 'domo' means.")
        first = await gateway.complete("live-test", [question], tools=tools, choice=choice)
        [call] = first.message.tool_calls
        assert call.name == "coach_search_vocabulary"
        result = await client.call_tool(call.name, call.arguments)
        assert not result.is_error, result.content

    answer = ToolResult(call.id, call.name, json.dumps(result.structured_content))
    second = await gateway.complete(
        "live-test", [question, first.message, answer], tools=tools, choice=choice
    )
    assert "house" in second.message.text.lower() or "home" in second.message.text.lower()
