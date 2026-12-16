import json
import os
import subprocess
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from mcp import Client, MCPError
from mcp.types import TextContent

from coach.context import AppContext
from coach.db.session import open_database
from coach.mcp_server.server import AGENT_TOOLS, READ_TOOLS, WRITE_TOOLS, create_server
from coach.services import learners, practice
from tests.fake_language import PLURAL_NOTE

ALL = READ_TOOLS | WRITE_TOOLS


@pytest.fixture
async def ana(context: AppContext) -> AsyncIterator[Client]:
    async with Client(create_server(context, 1, ALL)) as client:
        yield client


async def call(client: Client, tool: str, **arguments: Any) -> Any:
    """Call a tool that should work, and return its data."""
    result = await client.call_tool(tool, arguments)
    assert not result.is_error, result.content
    data = result.structured_content
    return data["result"] if data and set(data) == {"result"} else data


async def fail(client: Client, tool: str, **arguments: Any) -> str:
    """Call a tool that should fail, and return what the model is told."""
    result = await client.call_tool(tool, arguments)
    assert result.is_error
    [content] = result.content
    assert isinstance(content, TextContent)
    return content.text


async def word_id(client: Client, word: str) -> int:
    [found] = await call(client, "coach_search_vocabulary", language="eo", query=word)
    return found["word_id"]


def add_exercise(context: AppContext, learner_id: int = 1) -> int:
    with context.sessions.begin() as session:
        return practice.save_exercise(session, learner_id, "eo", "grammar_practice", {}).id


# --- What a model sees ----------------------------------------------------------------


@pytest.mark.anyio
async def test_every_tool_explains_itself(ana: Client):
    tools = (await ana.list_tools()).tools
    assert {tool.name for tool in tools} == ALL
    for tool in tools:
        assert tool.title and tool.description and tool.output_schema, tool.name
        assert tool.annotations
        assert tool.annotations.read_only_hint is (tool.name in READ_TOOLS)
        assert "learner" not in str(tool.input_schema["properties"].keys())


@pytest.mark.anyio
async def test_the_instructions_name_the_languages(context: AppContext):
    async with Client(create_server(context, 2)) as beto:
        assert "They are learning: Esperanto (eo), Esperanto (ido)." in (beto.instructions or "")


@pytest.mark.anyio
async def test_each_agent_only_has_its_own_tools(context: AppContext):
    for role, allowed in AGENT_TOOLS.items():
        assert allowed <= ALL, role
        async with Client(create_server(context, 1, allowed)) as client:
            assert {tool.name for tool in (await client.list_tools()).tools} == allowed
            for tool in ALL - allowed:
                assert "Unknown tool" in await fail(client, tool)
    writers = [role for role, allowed in AGENT_TOOLS.items() if allowed & WRITE_TOOLS]
    assert writers == ["evaluation"]


# --- Reading ---------------------------------------------------------------------------


@pytest.mark.anyio
async def test_a_new_learner(ana: Client):
    profile = await call(ana, "coach_get_profile", language="eo")
    assert profile == {
        "name": "Ana",
        "language": "eo",
        "level": None,
        "words_learning": 0,
        "words_known": 0,
        "words_due": 0,
        "weak_grammar": [],
    }
    words = await call(ana, "coach_get_practice_words", language="eo", limit=2)
    assert words["due"] == []
    assert [word["word"] for word in words["new"]] == ["esti", "kato"]
    assert await call(ana, "coach_get_history", language="eo") == []


@pytest.mark.anyio
async def test_looking_up_words_and_sentences(ana: Client):
    [cat] = await call(ana, "coach_search_vocabulary", language="eo", query="katoj")
    assert (cat["word"], cat["type"], cat["meaning"]) == ("kato", "noun", "cat")
    [sentence] = await call(ana, "coach_find_sentences", word_id=cat["word_id"])
    assert sentence == {
        "text": "Kato estas granda.",
        "translation": "A cat is big.",
        "source": "https://tatoeba.org/sentences/show/2",
    }
    # Nothing matches exactly, so it looks for a similar meaning.
    similar = await call(ana, "coach_search_vocabulary", language="eo", query="a house or home")
    assert similar[0]["word"] == "domo"


@pytest.mark.anyio
async def test_grammar(ana: Client):
    topics = await call(ana, "coach_list_grammar", language="eo")
    assert topics == [{"key": "plural", "title": "Plural nouns", "level": "A1"}]
    assert await call(ana, "coach_list_grammar", language="eo", level="B2") == []
    note = await call(ana, "coach_get_grammar_point", language="eo", key="plural")
    assert note["text"] == PLURAL_NOTE


@pytest.mark.anyio
async def test_knowledge_comes_with_papers_to_cite(ana: Client):
    question = "review previously learned material at separated time intervals"
    [first, *_] = await call(ana, "coach_search_knowledge", query=question)
    assert (first["collection"], first["key"]) == ("techniques", "spaced-repetition")
    assert first["sources"][0]["source_id"] == "kim-webb-2022"
    assert "http" not in str(first["sources"]), "models cite by ID and never handle links"

    general = await call(ana, "coach_search_knowledge", query="plural noun", limit=20)
    assert "grammar" not in {passage["collection"] for passage in general}
    [note] = await call(
        ana, "coach_search_knowledge", query="plural", language="eo", collection="grammar"
    )
    assert note["key"] == "plural"


# --- Writing ---------------------------------------------------------------------------


@pytest.mark.anyio
async def test_reviewing_a_word_schedules_it(ana: Client):
    cat = await word_id(ana, "kato")
    reviewed = await call(ana, "coach_review_word", word_id=cat, recall="again")
    assert reviewed["word"] == "kato"
    profile = await call(ana, "coach_get_profile", language="eo")
    assert profile["words_learning"] == 1
    new = (await call(ana, "coach_get_practice_words", language="eo"))["new"]
    assert "kato" not in {word["word"] for word in new}


@pytest.mark.anyio
async def test_recording_a_result_updates_the_profile(ana: Client, context: AppContext):
    exercise_id = add_exercise(context)
    cat = await word_id(ana, "kato")
    for _ in range(3):
        await call(
            ana,
            "coach_record_result",
            exercise_id=exercise_id,
            answer="du kato",
            score=0.2,
            feedback="Remember the ending.",
            mistakes=[
                {
                    "category": "grammar",
                    "learner_text": "du kato",
                    "correction": "du katoj",
                    "grammar_key": "plural",
                }
            ],
            words=[{"word_id": cat, "recall": "good"}],
            grammar=[{"grammar_key": "plural", "score": 0}],
        )
    profile = await call(ana, "coach_get_profile", language="eo")
    [weak] = profile["weak_grammar"]
    assert (weak["key"], weak["level"], weak["mastery"]) == ("plural", "A1", 0.17)
    history = await call(ana, "coach_get_history", language="eo", limit=1)
    assert history[0]["mistakes"][0]["grammar_key"] == "plural"
    assert history[0]["feedback"] == "Remember the ending."


@pytest.mark.anyio
async def test_a_bad_result_saves_nothing(ana: Client, context: AppContext):
    exercise_id = add_exercise(context)
    cat = await word_id(ana, "kato")
    message = await fail(
        ana,
        "coach_record_result",
        exercise_id=exercise_id,
        answer="x",
        score=1,
        words=[{"word_id": cat, "recall": "good"}],
        grammar=[{"grammar_key": "past", "score": 1}],
    )
    assert "coach_list_grammar" in message
    assert await call(ana, "coach_get_history", language="eo") == []
    assert (await call(ana, "coach_get_profile", language="eo"))["words_learning"] == 0


# --- Mistakes a model can make ------------------------------------------------------------


@pytest.mark.anyio
async def test_errors_tell_the_model_what_to_do(ana: Client):
    assert "Use one of: eo" in await fail(ana, "coach_get_profile", language="ido")
    assert "coach_search_vocabulary" in await fail(ana, "coach_find_sentences", word_id=999)
    assert "less than or equal to 20" in await fail(
        ana, "coach_get_history", language="eo", limit=500
    )
    assert "no eo grammar note called past" in await fail(
        ana, "coach_get_grammar_point", language="eo", key="past"
    )
    assert "'good'" in await fail(ana, "coach_review_word", word_id=1, recall="perfect")


@pytest.mark.anyio
async def test_a_learner_cannot_reach_another_learners_data(ana: Client, context: AppContext):
    async with Client(create_server(context, 2, ALL)) as beto:
        [ido_cat] = await call(beto, "coach_search_vocabulary", language="ido", query="kato")
        await call(beto, "coach_review_word", word_id=ido_cat["word_id"], recall="good")
    assert "isn't learning 'ido'" in await fail(
        ana, "coach_review_word", word_id=ido_cat["word_id"], recall="good"
    )
    theirs = add_exercise(context, learner_id=2)
    assert "no exercise" in await fail(
        ana, "coach_record_result", exercise_id=theirs, answer="x", score=1
    )


# --- Resources and prompts --------------------------------------------------------------


@pytest.mark.anyio
async def test_resources(ana: Client):
    listed = {str(resource.uri) for resource in (await ana.list_resources()).resources}
    assert listed == {"coach://profile", "coach://techniques"}

    async def read(uri: str) -> str:
        [content] = (await ana.read_resource(uri)).contents
        return content.text  # pyright: ignore[reportAttributeAccessIssue]

    assert '"Ana"' in await read("coach://profile")
    assert "https://doi.org/10.1111/lang.12479" in await read("coach://techniques")
    assert (await read("coach://grammar/eo/plural")).startswith("# Plural nouns")
    with pytest.raises(MCPError, match="no eo grammar note"):
        await ana.read_resource("coach://grammar/eo/past")


@pytest.mark.anyio
async def test_the_practice_prompt_only_promises_what_the_server_allows(context: AppContext):
    for allowed, saves in ((READ_TOOLS, False), (ALL, True)):
        async with Client(create_server(context, 1, allowed)) as client:
            prompt = await client.get_prompt("practice_session", {"language": "eo"})
            [message] = prompt.messages
            assert isinstance(message.content, TextContent)
            assert "Esperanto (eo)" in message.content.text
            assert ("save how well" in message.content.text) is saves


# --- The command that outside apps start ---------------------------------------------------


def start_stdio_server(data_dir: Path) -> subprocess.Popen[str]:
    """Run `coach mcp` the way Claude Desktop does, up to a finished handshake."""
    process = subprocess.Popen(
        [sys.executable, "-c", "from coach.cli import main; main()", "mcp"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=(data_dir / "stderr.txt").open("w"),
        text=True,
        encoding="utf-8",
        env=os.environ | {"COACH_DATA_DIR": str(data_dir)},
    )
    hello = {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "1"},
    }
    send(process, {"id": 1, "method": "initialize", "params": hello})
    assert process.stdout
    assert json.loads(process.stdout.readline())["result"]["serverInfo"]["name"]
    send(process, {"method": "notifications/initialized"})
    return process


def send(process: subprocess.Popen[str], message: dict[str, Any]) -> None:
    assert process.stdin
    process.stdin.write(json.dumps({"jsonrpc": "2.0"} | message) + "\n")
    process.stdin.flush()


@pytest.mark.parametrize("sudden", [False, True], ids=["normal", "sudden"])
def test_the_server_leaves_quietly_when_the_app_closes(tmp_path: Path, sudden: bool):
    sessions = open_database(tmp_path / "coach.db")
    with sessions.begin() as session:
        learners.create_learner(session, "Ana", ["es"])
    sessions.kw["bind"].dispose()

    process = start_stdio_server(tmp_path)
    assert process.stdin and process.stdout
    if sudden:
        for number in range(2, 8):
            send(process, {"id": number, "method": "tools/list"})
        process.stdout.close()
    process.stdin.close()
    assert process.wait(timeout=20) == 0
    assert (tmp_path / "stderr.txt").read_text() == ""
