"""Read and understand, Write and improve, and Conversation, with a scripted model."""

import json
from collections.abc import AsyncIterator, Callable
from typing import Any

import pytest

from coach.agents.conversation import MAX_TURNS, Conversations, open_conversations
from coach.agents.grade import grade_exercise
from coach.agents.make import make_exercise
from coach.agents.trace import Trace
from coach.context import AppContext
from coach.db.models import Exercise
from coach.exercises.build import THEMES
from coach.exercises.content import Content
from coach.llm.base import (
    AssistantMessage,
    Completion,
    ErrorKind,
    LLMError,
    StopReason,
    ToolCall,
    UserMessage,
)
from coach.services import progress
from coach.services.errors import (
    AlreadyAnsweredError,
    NotFoundError,
    NotReadyError,
    WrongAnswerCountError,
)
from tests.scripted_provider import ScriptedProvider

pytestmark = pytest.mark.anyio

ANA = 1
BUSY = LLMError(ErrorKind.PROVIDER_ERROR, "Too busy")
PLAN = json.dumps({"focus": "pets", "reason": "Cats are fun."})
LOOKUP = Completion(
    AssistantMessage(
        "",
        (ToolCall("a", "coach_search_knowledge", {"query": "input", "collection": "techniques"}),),
    ),
    StopReason.TOOL_CALLS,
    "scripted",
)
TIP = {"tip": "It helps.", "source_ids": ["sangers-2025"]}
TEXT = "Kato estas granda. Domo estas granda. " * 6
READING: dict[str, Any] = {
    "intro": TEXT,
    "tasks": [
        {"question": "What is big?", "answers": ["the cat and the house"]},
        {"question": "What size is the cat?", "answers": ["big", "large"]},
        {"question": "How many animals are there?", "answers": ["one"]},
    ],
    **TIP,
}
WRITING: dict[str, Any] = {
    "intro": "Write about your cat. Say what it looks like and where it lives.",
    "tasks": [{"question": "Write 3 to 6 sentences.", "answers": ["Kato estas granda."]}],
    **TIP,
}
CONVERSATION: dict[str, Any] = {
    "intro": "You are in a pet shop. You want to buy a cat.",
    "tasks": [
        {"question": "Find out if the cat is big.", "answers": ["It is very big"]},
        {"question": "Find out what it costs.", "answers": ["Secret price 99"]},
    ],
    **TIP,
}

type Use = Callable[..., ScriptedProvider]


@pytest.fixture
def use(context: AppContext, monkeypatch: pytest.MonkeyPatch) -> Use:
    def install(*replies: str | Completion | LLMError) -> ScriptedProvider:
        provider = ScriptedProvider(replies)
        monkeypatch.setattr(context.registry, "get", lambda _id: provider)
        return provider

    return install


@pytest.fixture
async def conversations(context: AppContext) -> AsyncIterator[Conversations]:
    async with open_conversations(context, context.installation.settings.data_dir) as conversations:
        yield conversations


async def make(context: AppContext, kind: str) -> tuple[int, Content, Trace]:
    trace = Trace()
    exercise_id = await make_exercise(context, trace, ANA, "eo", kind)
    with context.sessions() as session:
        return (
            exercise_id,
            Content.model_validate(session.get_one(Exercise, exercise_id).content),
            trace,
        )


def feedback(*fixes: tuple[str, str], goals: tuple[int, ...] = ()) -> str:
    return json.dumps(
        {
            "mistakes": [
                {
                    "learner_text": wrong,
                    "correction": right,
                    "explanation": "Because.",
                    "category": "grammar",
                }
                for wrong, right in fixes
            ],
            "goals_reached": goals,
            "comment": "Well done. Watch the endings.",
        }
    )


# --- Read and understand -----------------------------------------------------------------------


async def test_reading_is_about_a_theme_and_needs_no_grammar_note(context: AppContext, use: Use):
    model = use(PLAN, LOOKUP, json.dumps(READING))
    _, content, trace = await make(context, "reading")
    assert (content.focus, content.grammar_key) == ("pets", None)
    assert content.intro == TEXT
    assert content.tasks[0].prompt == "What is big?"
    assert "coach_get_grammar_point" not in [step.summary for step in trace.steps]
    assert "Theme: pets" in str(model.requests[-1].messages)


@pytest.mark.parametrize(
    ("text", "complaint"),
    [
        ("Kato estas granda.", "has 3 words"),
        ("This text is written in the wrong language entirely. " * 5, "wrong language"),
    ],
)
async def test_a_text_that_is_too_short_or_too_hard_is_rejected(
    context: AppContext, use: Use, text: str, complaint: str
):
    model = use(PLAN, LOOKUP, json.dumps(READING | {"intro": text}), json.dumps(READING))
    _, content, _ = await make(context, "reading")
    assert content.intro == TEXT
    [message] = model.requests[-1].messages
    assert isinstance(message, UserMessage) and complaint in message.text


async def test_reading_answers_are_judged_for_understanding(context: AppContext, use: Use):
    use(PLAN, LOOKUP, json.dumps(READING))
    exercise_id, _, _ = await make(context, "reading")
    item = {
        "number": 1,
        "explanation": "Yes.",
        "correct": True,
        "corrected": "",
        "category": "meaning",
    }
    model = use(json.dumps({"items": [item]}))
    result = await grade_exercise(context, ANA, exercise_id, ["both of them", "LARGE", ""])
    assert [verdict.correct for verdict in result.verdicts] == [True, True, False]
    assert TEXT.strip() in str(model.requests[0].messages)


async def test_reading_without_a_model_uses_real_sentences(context: AppContext):
    _, content, _ = await make(context, "reading")
    assert content.tasks[0].prompt == "What does this mean? Kato estas granda."
    assert content.tasks[0].answers == ["A cat is big."]


async def test_themes_rotate_without_a_model(context: AppContext, use: Use):
    for theme in THEMES[:2]:
        use(BUSY, LOOKUP, json.dumps(WRITING))
        exercise_id, content, _ = await make(context, "writing")
        assert content.focus == theme
        use(feedback())
        await grade_exercise(context, ANA, exercise_id, ["Kato estas granda."])


# --- Write and improve ----------------------------------------------------------------------------


async def test_writing_twice(context: AppContext, use: Use):
    use(PLAN, LOOKUP, json.dumps(WRITING))
    exercise_id, _, _ = await make(context, "writing")

    use(feedback(("du kato", "du katoj"), ("granda domo", "granda domoj")))
    first_text = "Mi havas du kato. Granda domo. Kato estas granda. Bona."
    first = await grade_exercise(context, ANA, exercise_id, [first_text])
    [verdict] = first.verdicts
    assert (verdict.correct, len(verdict.fixes)) == (False, 2)
    assert first.score == pytest.approx(0.75)
    assert (first.attempts_left, first.earlier_mistakes) == (1, [])
    assert verdict.expected == "", "the example waits until the learner has tried twice"

    model = use(feedback())
    second = await grade_exercise(context, ANA, exercise_id, ["Mi havas du katoj."])
    assert "second version" in str(model.requests[0].messages)
    assert "du katoj" in str(model.requests[0].messages)
    assert (second.score, second.attempts_left, second.earlier_mistakes) == (1, 0, [2])
    assert second.verdicts[0].expected == "Kato estas granda."

    with pytest.raises(AlreadyAnsweredError):
        await grade_exercise(context, ANA, exercise_id, ["Again."])


async def test_corrections_of_words_the_learner_never_wrote_are_dropped(
    context: AppContext, use: Use
):
    use(PLAN, LOOKUP, json.dumps(WRITING))
    exercise_id, _, _ = await make(context, "writing")
    use(
        feedback(
            ("la hundo", "la hundoj"),  # not in the text
            ("Kato", "Kato"),  # changes nothing
            ("kat", "kato"),  # only part of a word
            ("kato estas", "katoj estas"),
        )
    )
    result = await grade_exercise(context, ANA, exercise_id, ["Kato estas granda."])
    assert [fix.correction for fix in result.verdicts[0].fixes] == ["katoj estas"]
    with context.sessions() as session:
        [attempt] = progress.history(session, ANA, "eo")
        assert [mistake.correction for mistake in attempt.mistakes] == ["katoj estas"]


async def test_a_text_that_could_not_be_checked_can_be_sent_again(context: AppContext, use: Use):
    use(PLAN, LOOKUP, json.dumps(WRITING))
    exercise_id, _, _ = await make(context, "writing")
    use(BUSY)
    result = await grade_exercise(context, ANA, exercise_id, ["Kato estas granda."])
    assert (result.score, result.attempts_left) == (None, 2)
    assert "Try again" in result.verdicts[0].explanation
    use(feedback())
    result = await grade_exercise(context, ANA, exercise_id, ["Kato estas granda."])
    assert (result.score, result.attempts_left) == (1, 1)


async def test_an_empty_text_is_not_sent_to_a_model(context: AppContext, use: Use):
    use(PLAN, LOOKUP, json.dumps(WRITING))
    exercise_id, _, _ = await make(context, "writing")
    model = use()
    with pytest.raises(WrongAnswerCountError, match="Write something"):
        await grade_exercise(context, ANA, exercise_id, ["  "])
    assert model.requests == []


@pytest.mark.parametrize("kind", ["writing", "conversation"])
async def test_some_exercises_say_plainly_that_they_need_a_model(context: AppContext, kind: str):
    with pytest.raises(NotReadyError, match="needs a language model"):
        await make(context, kind)


# --- Conversation ---------------------------------------------------------------------------


async def start_chat(context: AppContext, use: Use) -> int:
    use(PLAN, LOOKUP, json.dumps(CONVERSATION))
    exercise_id, _, _ = await make(context, "conversation")
    return exercise_id


async def test_a_conversation_from_start_to_feedback(
    context: AppContext, use: Use, conversations: Conversations
):
    exercise_id = await start_chat(context, use)
    model = use("Saluton!", "Jes, tre granda.")
    await conversations.say(ANA, exercise_id, "Saluton")
    turns = await conversations.say(ANA, exercise_id, "Ĉu la kato estas granda?")
    assert [turn["speaker"] for turn in turns] == ["learner", "partner"] * 2
    assert turns[-1]["text"] == "Jes, tre granda."

    first, second = model.requests
    assert "Secret price 99" in first.system, "the partner knows the facts"
    assert [type(message).__name__ for message in second.messages] == [
        "UserMessage",
        "AssistantMessage",
        "UserMessage",
    ]

    model = use(feedback(("la kato", "la katoj"), ("tre granda", "x"), goals=(1, 7)))
    result = await grade_exercise(context, ANA, exercise_id, [], turns)
    [verdict] = result.verdicts
    assert verdict.goals_reached == [1]
    assert [fix.learner_text for fix in verdict.fixes] == ["la kato"], "not the partner's words"
    assert result.score == pytest.approx((0.5 + 0.5) / 2)
    assert "partner: Jes, tre granda." in str(model.requests[0].messages)

    with pytest.raises(NotReadyError, match="finished"):
        await conversations.say(ANA, exercise_id, "Adiaŭ")


async def test_a_conversation_survives_a_restart(context: AppContext, use: Use):
    exercise_id = await start_chat(context, use)
    data_dir = context.installation.settings.data_dir
    use("Saluton!")
    async with open_conversations(context, data_dir) as before:
        await before.say(ANA, exercise_id, "Saluton")
    async with open_conversations(context, data_dir) as after:
        assert [t["text"] for t in await after.turns(ANA, exercise_id)] == ["Saluton", "Saluton!"]


async def test_a_failed_turn_can_be_sent_again(
    context: AppContext, use: Use, conversations: Conversations
):
    exercise_id = await start_chat(context, use)
    use(BUSY, "Saluton!")
    with pytest.raises(LLMError):
        await conversations.say(ANA, exercise_id, "Saluton")
    assert await conversations.turns(ANA, exercise_id) == []
    assert len(await conversations.say(ANA, exercise_id, "Saluton")) == 2


async def test_conversations_end(context: AppContext, use: Use, conversations: Conversations):
    exercise_id = await start_chat(context, use)
    use(*["Jes."] * MAX_TURNS)
    for _ in range(MAX_TURNS):
        await conversations.say(ANA, exercise_id, "Ĉu?")
    with pytest.raises(NotReadyError, match="enough"):
        await conversations.say(ANA, exercise_id, "Ĉu?")


async def test_only_your_own_conversations(
    context: AppContext, use: Use, conversations: Conversations
):
    exercise_id = await start_chat(context, use)
    with pytest.raises(NotFoundError):
        await conversations.say(2, exercise_id, "Saluton")
    review_id, _, _ = await make(context, "word_review")
    with pytest.raises(NotFoundError, match="isn't a conversation"):
        await conversations.turns(ANA, review_id)


async def test_finishing_before_saying_anything(
    context: AppContext, use: Use, conversations: Conversations
):
    exercise_id = await start_chat(context, use)
    with pytest.raises(WrongAnswerCountError, match="Write something"):
        await grade_exercise(
            context, ANA, exercise_id, [], await conversations.turns(ANA, exercise_id)
        )
