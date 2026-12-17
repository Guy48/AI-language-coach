"""The MCP server, through a real client."""

from collections.abc import AsyncIterator
from typing import Any

import pytest
from mcp import Client
from mcp.types import TextContent

from coach.context import AppContext
from coach.mcp_server.server import AGENT_TOOLS, READ_TOOLS, create_server
from coach.services import practice
from tests.fakes.language import PLURAL_NOTE

pytestmark = pytest.mark.anyio

ANA, BETO = 1, 2
ALL_TOOLS = READ_TOOLS.union(*AGENT_TOOLS.values())


@pytest.fixture
async def ana(context: AppContext) -> AsyncIterator[Client]:
    async with Client(create_server(context, ANA, ALL_TOOLS)) as client:
        yield client


async def call(client: Client, tool: str, **arguments: Any) -> Any:
    result = await client.call_tool(tool, arguments)
    assert not result.is_error, result.content
    data = result.structured_content or {}
    return data.get("result", data)


async def fail(client: Client, tool: str, **arguments: Any) -> str:
    """Call a tool that should fail, and return what the model is told."""
    result = await client.call_tool(tool, arguments)
    assert result.is_error
    [content] = result.content
    assert isinstance(content, TextContent)
    return content.text


# --- Who may do what ----------------------------------------------------------------------


async def test_each_agent_only_has_its_own_tools(context: AppContext):
    for role, allowed in AGENT_TOOLS.items():
        async with Client(create_server(context, ANA, allowed)) as client:
            tools = (await client.list_tools()).tools
            assert {tool.name for tool in tools} == allowed, role
            for tool in ALL_TOOLS - allowed:
                assert "Unknown tool" in await fail(client, tool)


async def test_outside_apps_can_only_read(context: AppContext):
    async with Client(create_server(context, ANA)) as client:
        tools = (await client.list_tools()).tools
        assert "Unknown tool" in await fail(client, "coach_record_result")
    assert {tool.name for tool in tools} == READ_TOOLS
    assert all(tool.annotations and tool.annotations.read_only_hint for tool in tools)


async def test_a_server_belongs_to_one_learner(ana: Client, context: AppContext):
    for tool in (await ana.list_tools()).tools:
        assert "learner" not in str(tool.input_schema["properties"].keys())
    with context.sessions.begin() as session:
        betos = practice.save_exercise(session, BETO, "eo", "word_review", {}).id
    message = await fail(
        ana, "coach_record_result", exercise_id=betos, score=1, mistakes=[], words=[]
    )
    assert f"There is no exercise with ID {betos}" in message


async def test_models_learn_the_language_codes_and_how_to_recover(ana: Client):
    assert "They are learning: Esperanto (eo)." in (ana.instructions or "")
    assert "Use one of: eo" in await fail(ana, "coach_get_profile", language="es")
    message = await fail(ana, "coach_get_grammar_point", language="eo", key="past")
    assert "Find keys with coach_list_grammar" in message


# --- The tools -------------------------------------------------------------------------------


async def test_words_and_sentences(ana: Client):
    [cat] = await call(ana, "coach_search_vocabulary", language="eo", query="katoj")
    assert (cat["word"], cat["type"], cat["meaning"]) == ("kato", "noun", "cat")
    [sentence] = await call(ana, "coach_find_sentences", word_id=cat["word_id"])
    assert sentence == {
        "text": "Kato estas granda.",
        "translation": "A cat is big.",
        "source": "https://tatoeba.org/sentences/show/2",
    }


async def test_grammar(ana: Client):
    topics = await call(ana, "coach_list_grammar", language="eo")
    assert topics == [{"key": "plural", "title": "Plural nouns", "level": "A1"}]
    note = await call(ana, "coach_get_grammar_point", language="eo", key="plural")
    assert note["text"] == PLURAL_NOTE


async def test_knowledge_comes_with_papers_to_cite(ana: Client):
    question = "review previously learned material at separated time intervals"
    [first, *_] = await call(ana, "coach_search_knowledge", query=question)
    assert (first["collection"], first["key"]) == ("techniques", "spaced-repetition")
    assert first["sources"][0]["source_id"] == "kim-webb-2022"
    assert "http" not in str(first["sources"]), "models cite by ID and never handle links"


async def test_recording_results_updates_the_profile(ana: Client, context: AppContext):
    [cat] = await call(ana, "coach_search_vocabulary", language="eo", query="kato")
    mistake = {"category": "grammar", "learner_text": "du kato", "correction": "du katoj"}
    for _ in range(3):
        with context.sessions.begin() as session:
            content = {"focus": "plural", "grammar_key": "plural"}
            exercise = practice.save_exercise(session, ANA, "eo", "grammar_practice", content)
        await call(
            ana,
            "coach_record_result",
            exercise_id=exercise.id,
            score=0,
            mistakes=[mistake],
            words=[{"word_id": cat["word_id"], "recall": "good"}],
        )

    profile = await call(ana, "coach_get_profile", language="eo")
    assert profile["words_learning"] == 1
    [weak] = profile["weak_grammar"]
    assert (weak["key"], weak["level"], weak["mastery"]) == ("plural", "A1", 0.17)
    [latest, *_] = await call(ana, "coach_get_history", language="eo")
    assert (latest["focus"], latest["mistakes"][0]["correction"]) == ("plural", "du katoj")
    words = await call(ana, "coach_get_practice_words", language="eo")
    assert "kato" not in {word["word"] for word in words["new"]}


async def test_the_resource_and_the_prompt(ana: Client):
    note = await ana.read_resource("coach://grammar/eo/plural")
    assert "# Plural nouns" in str(note.contents)
    prompt = await ana.get_prompt("practice_session", {"language": "eo"})
    assert "Wait for my answer" in str(prompt.messages)
