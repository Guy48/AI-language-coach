"""The model layer, with a real LangChain client and a local server in place of OpenAI."""

import os
import socket
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from langchain.messages import HumanMessage
from pydantic import BaseModel

from coach import llm
from coach.api.app import create_app
from coach.config import Settings
from coach.llm import PROVIDERS, ModelError, Models, OpenModel
from tests.fakes.language import FakeEmbedder
from tests.fakes.server import FakeServer

HELLO: list[Any] = [HumanMessage("Hello")]
KEY = "sk-new-key"


class Answer(BaseModel):
    number: int


@pytest.fixture(autouse=True)
def environment(server: FakeServer, monkeypatch: pytest.MonkeyPatch) -> None:
    """Only OpenAI has a key. Everything is put back after the test, also what the app sets."""
    monkeypatch.setenv("COACH_MODEL", "openai:old")
    for provider in PROVIDERS.values():
        if provider.key_name:
            monkeypatch.setenv(provider.key_name, "")
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    monkeypatch.setenv("OPENAI_BASE_URL", server.url)
    monkeypatch.setenv("OLLAMA_HOST", server.url)


@pytest.fixture
def models() -> Models:
    return Models(Settings(model="openai:test"))


def reply_with(server: FakeServer, **message: Any) -> None:
    choice = {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", **message}}
    usage = {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7}
    body = {"id": "1", "object": "chat.completion", "created": 0, "model": "test", "usage": usage}
    server.add_json("/chat/completions", body | {"choices": [choice]})


# --- Replies -------------------------------------------------------------------------------


@pytest.mark.anyio
async def test_a_structured_reply(models: Models, server: FakeServer):
    reply_with(server, content='{"number": 3}')
    answer, message = await models.write(Answer, HELLO)
    assert answer == Answer(number=3)
    assert message.usage_metadata and message.usage_metadata["input_tokens"] == 5


@pytest.mark.anyio
async def test_a_reply_that_uses_a_tool(models: Models, server: FakeServer):
    function = {"name": "look_up", "arguments": '{"word": "kato"}'}
    reply_with(
        server, content=None, tool_calls=[{"id": "1", "type": "function", "function": function}]
    )
    tool = {"name": "look_up", "description": "Look up a word", "parameters": {"type": "object"}}
    message = await models.chat(HELLO, [tool])
    assert [(call["name"], call["args"]) for call in message.tool_calls] == [
        ("look_up", {"word": "kato"})
    ]


@pytest.mark.anyio
async def test_every_failure_is_a_model_error(models: Models, server: FakeServer):
    reply_with(server, content="not json")
    with pytest.raises(ModelError):
        await models.write(Answer, HELLO)
    del server.files["/chat/completions"]
    with pytest.raises(ModelError):
        await models.write(Answer, HELLO)
    for name, problem in (("nobody:test", "no provider"), ("google_genai:test", "needs an API")):
        with pytest.raises(ModelError, match=problem):
            await Models(Settings(model=name)).write(Answer, HELLO)


@pytest.mark.anyio
async def test_a_model_that_never_answers_is_given_up_on(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setitem(llm.PROVIDERS, "openai", replace(PROVIDERS["openai"], timeout=0.3))
    with closing(socket.create_server(("127.0.0.1", 0))) as silent:
        monkeypatch.setenv("OPENAI_BASE_URL", f"http://127.0.0.1:{silent.getsockname()[1]}")
        with pytest.raises(ModelError, match="didn't answer within"):
            await Models(Settings(model="openai:test")).write(Answer, HELLO)


class Refused(Exception):
    """OpenAI, Claude and Ollama give a `status_code`, and Gemini gives a `code`."""

    def __init__(self, code: int, name: str = "status_code"):
        super().__init__("A long technical text")
        setattr(self, name, code)


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("provider", "error", "explanation"),
    [
        ("openai", Refused(401), "OpenAI didn't accept the API key."),
        ("google_genai", Exception("400 API key not valid."), "didn't accept the API key."),
        ("google_genai", Refused(404, "code"), "Google Gemini has no model called test."),
        ("ollama", Refused(404), "Get it with: ollama pull test"),
        ("openai", Refused(429), "reached your limit at OpenAI"),
        ("anthropic", Refused(529), "Anthropic Claude is too busy right now."),
        ("openai", Refused(418), "A long technical text"),
    ],
)
async def test_common_problems_are_explained(provider: str, error: Exception, explanation: str):
    class Client:
        def bind_tools(self, tools):
            return self

        async def ainvoke(self, messages):
            raise error

    client: Any = Client()
    with pytest.raises(ModelError) as problem:
        await OpenModel(PROVIDERS[provider], "test", client).chat(HELLO, [])
    assert explanation in str(problem.value)


# --- Choosing a model in the app --------------------------------------------------------------


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    """The app with the real model layer, and a .env that has more than models in it."""
    settings.env_file.write_text("# My keys\nOTHER=1\nOPENAI_API_KEY=test\n", encoding="utf-8")
    with TestClient(create_app(settings, FakeEmbedder())) as client:
        yield client


def choose(client: TestClient, provider: str, model: str, api_key: str = ""):
    body = {"provider": provider, "model": model, "api_key": api_key}
    return client.put("/api/model", json=body)


def test_a_chosen_model_is_used_at_once_and_after_a_restart(
    client: TestClient, server: FakeServer, settings: Settings
):
    assert client.get("/api/model").json()["model"] == "old"
    reply_with(server, content='{"works": true}')
    chosen = choose(client, "openai", "new", KEY)
    assert (chosen.json()["provider"], chosen.json()["model"]) == ("openai", "new")
    assert KEY not in chosen.text + client.get("/api/model").text, "the key stays on the server"

    assert os.environ["OPENAI_API_KEY"] == KEY
    assert Models(Settings()).model == "new"
    assert settings.env_file.read_text("utf-8") == (
        f"# My keys\nOTHER=1\nOPENAI_API_KEY='{KEY}'\nCOACH_MODEL='openai:new'\n"
    )


def test_a_saved_key_is_kept(client: TestClient, server: FakeServer, settings: Settings):
    reply_with(server, content='{"works": true}')
    assert choose(client, "openai", "new").status_code == 200
    assert "OPENAI_API_KEY=test\n" in settings.env_file.read_text("utf-8")


@pytest.mark.parametrize(
    ("provider", "model", "key", "problem"),
    [
        ("openai", "new", KEY, "OpenAI has no model called new"),  # the server says 404
        ("google_genai", "new", "", "Google Gemini needs an API key"),
        ("nobody", "new", "", "no provider called nobody"),
        ("openai", "", "", "without spaces"),
        ("openai", "new", "key\nCOACH_DATA_DIR=elsewhere", "without spaces"),
    ],
)
def test_a_model_that_doesnt_work_changes_nothing(
    client: TestClient, settings: Settings, provider: str, model: str, key: str, problem: str
):
    before = settings.env_file.read_text("utf-8")
    reply = choose(client, provider, model, key)
    assert reply.status_code == 400
    assert problem in reply.json()["detail"]
    assert client.get("/api/model").json()["model"] == "old"
    assert settings.env_file.read_text("utf-8") == before
    assert os.environ["OPENAI_API_KEY"] == "test"


def test_the_choices_show_what_is_there(
    client: TestClient, server: FakeServer, monkeypatch: pytest.MonkeyPatch
):
    server.add_json("/api/tags", {"models": [{"model": "small:2b"}]})
    data = client.get("/api/model").json()
    providers = {item["key"]: item for item in data["providers"]}
    assert data["is_ready"] and providers["openai"]["has_key"]
    assert providers["anthropic"]["needs_key"] and not providers["anthropic"]["has_key"]
    assert providers["anthropic"]["models"], "some names to start with"
    assert providers["ollama"]["models"] == ["small:2b"]
    assert not providers["ollama"]["needs_key"]

    monkeypatch.setenv("OPENAI_API_KEY", "")
    del server.files["/api/tags"]  # Ollama isn't running
    data = client.get("/api/model").json()
    assert not data["is_ready"]
    assert data["providers"][-1]["models"] == []
