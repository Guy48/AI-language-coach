"""The model layer, with a real LangChain client and a local server in place of OpenAI."""

import socket
from contextlib import closing
from typing import Any

import pytest
from langchain.messages import HumanMessage
from pydantic import BaseModel

from coach.config import Settings
from coach.llm import AgentRole, ModelError, Models
from tests.fakes.server import FakeServer

pytestmark = pytest.mark.anyio

HELLO: list[Any] = [HumanMessage("Hello")]


class Answer(BaseModel):
    number: int


@pytest.fixture
def models(server: FakeServer, monkeypatch: pytest.MonkeyPatch) -> Models:
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    monkeypatch.setenv("OPENAI_BASE_URL", server.url)
    return Models(Settings(model="openai:test", agent_models={"evaluation": "nobody:test"}))


def reply_with(server: FakeServer, **message: Any) -> None:
    choice = {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", **message}}
    usage = {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7}
    body = {"id": "1", "object": "chat.completion", "created": 0, "model": "test", "usage": usage}
    server.add_json("/chat/completions", body | {"choices": [choice]})


async def test_a_structured_reply(models: Models, server: FakeServer):
    reply_with(server, content='{"number": 3}')
    answer, message = await models.write(AgentRole.LEARNING, Answer, HELLO)
    assert answer == Answer(number=3)
    assert message.usage_metadata and message.usage_metadata["input_tokens"] == 5


async def test_a_reply_that_uses_a_tool(models: Models, server: FakeServer):
    function = {"name": "look_up", "arguments": '{"word": "kato"}'}
    reply_with(
        server, content=None, tool_calls=[{"id": "1", "type": "function", "function": function}]
    )
    tool = {"name": "look_up", "description": "Look up a word", "parameters": {"type": "object"}}
    message = await models.chat(AgentRole.RETRIEVAL, HELLO, [tool])
    assert [(call["name"], call["args"]) for call in message.tool_calls] == [
        ("look_up", {"word": "kato"})
    ]


async def test_every_failure_is_a_model_error(models: Models, server: FakeServer):
    reply_with(server, content="not json")
    with pytest.raises(ModelError):
        await models.write(AgentRole.LEARNING, Answer, HELLO)
    del server.files["/chat/completions"]
    with pytest.raises(ModelError):
        await models.write(AgentRole.LEARNING, Answer, HELLO)
    with pytest.raises(ModelError, match="Can't use nobody:test"):
        await models.write(AgentRole.EVALUATION, Answer, HELLO)


async def test_a_model_that_never_answers_is_given_up_on(monkeypatch: pytest.MonkeyPatch):
    with closing(socket.create_server(("127.0.0.1", 0))) as silent:
        monkeypatch.setenv("OPENAI_API_KEY", "test")
        monkeypatch.setenv("OPENAI_BASE_URL", f"http://127.0.0.1:{silent.getsockname()[1]}")
        models = Models(Settings(model="openai:test", model_timeout=0.3))
        with pytest.raises(ModelError, match="didn't answer within"):
            await models.write(AgentRole.LEARNING, Answer, HELLO)
