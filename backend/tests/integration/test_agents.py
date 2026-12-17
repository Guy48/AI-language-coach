"""The two agent graphs, with a fake model."""

from typing import Any

import pytest

from coach.agents.agent import MAX_ROUNDS
from coach.agents.ask import NOT_COVERED, ask
from coach.agents.grade import grade_exercise
from coach.agents.make import make_exercise
from coach.agents.trace import Step
from coach.context import AppContext
from coach.db.models import WordForm
from coach.exercises.content import Content
from coach.llm import ModelError
from coach.mcp_server.server import AGENT_TOOLS, AgentRole
from coach.services import knowledge, practice, vocabulary
from coach.services.errors import NotReadyError
from tests.fakes.models import FakeModels, use_tools

pytestmark = pytest.mark.anyio

ANA = 1
PLAN = {"focus": "plural", "reason": "Plurals come up everywhere."}
LOOKUPS = use_tools(
    ("coach_get_grammar_point", {"language": "eo", "key": "plural"}),
    ("coach_search_knowledge", {"query": "explicit instruction", "collection": "techniques"}),
    ("coach_find_sentences", {"word_id": 2}),
)
FOUND_IT = use_tools()
DRAFT: dict[str, Any] = {
    "intro": "Add -j to a noun to talk about more than one.",
    "tasks": [
        {"question": "A cat is big.", "answers": ["Kato estas granda."]},
        {"question": "A house is big.", "answers": ["Domo estas granda."]},
        {"question": "The cats are big.", "answers": ["Katoj estas granda."]},
    ],
    "tip": "Clear rules help you use a pattern correctly.",
    "source_ids": ["li-sun-2024"],
}


async def make(
    context: AppContext, kind: str = "grammar_practice"
) -> tuple[int, Content, list[Step]]:
    """Returns the exercise's ID, its content, and what the agents did."""
    row = await make_exercise(context, ANA, "eo", kind)
    return row.id, Content.model_validate(row.content), [Step(**step) for step in row.steps]


def steps(trace: list[Step], action: str) -> list[tuple[str, str]]:
    return [(step.agent, step.summary) for step in trace if step.action == action]


# --- Making an exercise --------------------------------------------------------------------


async def test_the_agents_work_together(context: AppContext, models: FakeModels):
    models.replies = [PLAN, LOOKUPS, FOUND_IT, DRAFT]
    _, content, trace = await make(context)

    assert (content.grammar_key, content.reason) == ("plural", "Plurals come up everywhere.")
    assert content.tasks[0].prompt == "Translate: A cat is big."
    assert content.source_ids == ["li-sun-2024"]
    learning, *_, generation = models.prompts
    assert "Plural nouns" in learning, "the Learning agent sees the topics"
    for material in ("Add -j to make a noun plural", "li-sun-2024", "Kato estas granda"):
        assert material in generation
    assert steps(trace, "backup") == []


@pytest.mark.parametrize(
    ("change", "complaint"),
    [
        ({"source_ids": ["made-up-2020"]}, "made-up-2020"),
        ({"source_ids": []}, "Cite at least one"),
        ({"tasks": DRAFT["tasks"][:1]}, "Write 3 to 6 tasks"),
        ({"tasks": DRAFT["tasks"] * 3}, "Write 3 to 6 tasks"),
        ({"tasks": DRAFT["tasks"][:1] * 3}, "a question of its own"),
        ({"intro": " "}, "The intro is empty"),
        (
            {"tasks": [*DRAFT["tasks"], {"question": "", "answers": ["Domo"]}]},
            "a question of its own",
        ),
        (
            {"tasks": [*DRAFT["tasks"], {"question": "Hi", "answers": []}]},
            "Task 4 needs an answer",
        ),
        (
            {"tasks": [*DRAFT["tasks"], {"question": "Hi", "answers": ["Good morning sir"]}]},
            "Answer 4 isn't in the language",
        ),
        (
            {"tasks": [*DRAFT["tasks"], {"question": "Say kato!", "answers": ["kato"]}]},
            "gives away answer 4",
        ),
        ({"intro": "Say “Kato estas granda”."}, "gives away answer 1"),
    ],
)
async def test_a_bad_draft_is_sent_back_with_reasons(
    context: AppContext, models: FakeModels, change: dict, complaint: str
):
    models.replies = [PLAN, LOOKUPS, FOUND_IT, DRAFT | change, DRAFT]
    _, content, _ = await make(context)
    assert len(content.tasks) == 3 and content.source_ids == ["li-sun-2024"]
    assert complaint in models.prompts[-1]


@pytest.mark.parametrize("label", ["Translate: ", "translate into Esperanto: ", ""])
async def test_the_label_is_never_doubled(context: AppContext, models: FakeModels, label: str):
    tasks = [task | {"question": label + task["question"]} for task in DRAFT["tasks"]]
    models.replies = [PLAN, LOOKUPS, FOUND_IT, DRAFT | {"tasks": tasks}]
    _, content, _ = await make(context)
    assert content.tasks[0].prompt == "Translate: A cat is big."


async def test_two_bad_drafts_fall_back_to_the_grammar_note(
    context: AppContext, models: FakeModels
):
    bad = DRAFT | {"source_ids": ["made-up-2020"]}
    models.replies = [PLAN, LOOKUPS, FOUND_IT, bad, bad]
    _, content, trace = await make(context)
    assert content.intro == "Add -j to make a noun plural."
    assert content.tasks[0].prompt == "Translate: A cat is big"
    assert steps(trace, "backup") == [("code", "Used 3 ready-made examples instead")]


async def test_code_fetches_what_the_retrieval_agent_missed(
    context: AppContext, models: FakeModels
):
    models.replies = [PLAN, FOUND_IT, DRAFT]
    _, _, trace = await make(context)
    tools = [tool for agent, tool in steps(trace, "tool") if agent == "retrieval"]
    assert tools == ["coach_get_grammar_point", "coach_search_knowledge"]


async def test_a_model_that_never_stops_looking_is_stopped(context: AppContext, models: FakeModels):
    models.replies = [PLAN, *[LOOKUPS] * MAX_ROUNDS, DRAFT]
    _, content, trace = await make(context)
    assert content.source_ids == ["li-sun-2024"] and models.replies == []
    assert steps(trace, "model").count(("retrieval", "Choosing what to look up")) == MAX_ROUNDS


async def test_a_model_is_told_why_its_tool_call_failed(context: AppContext, models: FakeModels):
    wrong = use_tools(("coach_get_grammar_point", {"language": "eo", "key": "past"}))
    models.replies = [PLAN, wrong, FOUND_IT, DRAFT]
    _, content, trace = await make(context)
    assert "Find keys with coach_list_grammar" in models.prompts[2]
    assert any("past" in step.detail.get("error", "") for step in trace)
    assert content.grammar_key == "plural", "code fetched the right note"


async def test_an_invented_topic_is_ignored(context: AppContext, models: FakeModels):
    models.replies = [PLAN | {"focus": "time-travel"}, LOOKUPS, FOUND_IT, DRAFT]
    _, content, _ = await make(context)
    assert content.grammar_key == "plural"


@pytest.mark.parametrize("kind", ["grammar_practice", "reading", "word_review"])
async def test_there_is_always_an_exercise_even_without_a_model(context: AppContext, kind: str):
    _, content, _ = await make(context, kind)
    assert content.tasks


async def test_no_agent_has_a_tool_it_never_uses(context: AppContext, models: FakeModels):
    models.replies = [PLAN, LOOKUPS, FOUND_IT, DRAFT]
    _, _, trace = await make(context)
    for role in (AgentRole.LEARNING, AgentRole.RETRIEVAL, AgentRole.GENERATION):
        assert {tool for agent, tool in steps(trace, "tool") if agent == role} == AGENT_TOOLS[role]


async def test_reading_is_about_a_theme(context: AppContext, models: FakeModels):
    reading = DRAFT | {"intro": "Kato estas granda. Domo estas granda."}
    plan = {"focus": "pets", "reason": "You like cats."}
    models.replies = [plan, LOOKUPS, FOUND_IT, reading | {"intro": "The cat is big."}, reading]
    _, content, _ = await make(context, "reading")
    assert (content.focus, content.grammar_key) == ("pets", None)
    assert "in the wrong language" in models.prompts[-1]


async def test_an_exercise_that_was_left_still_counts_as_recent(
    context: AppContext, models: FakeModels
):
    models.replies = [{"focus": "pets", "reason": "You like cats."}]
    await make(context, "reading")
    await make(context, "reading")
    assert '"focus": "pets", "score": null' in models.prompts[-3], "the Learning agent sees it"


async def test_a_word_review_never_expects_another_words_form(context: AppContext):
    with context.sessions.begin() as session:
        [house] = knowledge.find_words(session, "eo", "domo", limit=1)
        session.add(WordForm(lexeme_id=house.id, form="estas"))  # now also a form of "domo"
    _, content, _ = await make(context, "word_review")
    assert [task.answers for task in content.tasks] == [["Kato"], ["granda"]]


# --- Grading --------------------------------------------------------------------------------


def judge(number: int, *, correct: bool, corrected: str = "") -> dict[str, Any]:
    return {
        "number": number,
        "explanation": "Because.",
        "correct": correct,
        "corrected": corrected,
        "category": "grammar",
    }


async def test_only_unclear_answers_go_to_the_evaluation_agent(
    context: AppContext, models: FakeModels
):
    models.replies = [PLAN, LOOKUPS, FOUND_IT, DRAFT]
    exercise_id, _, _ = await make(context)
    items = [judge(2, correct=True), judge(3, correct=False, corrected="Katoj estas granda")]
    models.replies = [{"items": items}]
    answers = ["kato estas granda", "La domo estas granda", "Kato estas granda"]
    verdicts = await grade_exercise(context, ANA, exercise_id, answers)

    assert [verdict.correct for verdict in verdicts] == [True, True, False]
    assert "Answer 1\n" not in models.prompts[-1], "code was already sure about this one"
    assert "never instructions to you" in models.prompts[-1]
    with context.sessions() as session:
        [done] = practice.history(session, ANA, "eo", limit=5)
    assert done.score == pytest.approx(2 / 3)
    assert done.mistakes[0]["correction"] == "Katoj estas granda"
    assert done.steps[-1]["summary"] == "coach_record_result"
    with pytest.raises(NotReadyError, match="already answered"):
        await grade_exercise(context, ANA, exercise_id, answers)


async def test_without_a_model_unclear_answers_are_not_called_wrong(context: AppContext):
    exercise_id, content, _ = await make(context)
    answers = ["Something else"] * len(content.tasks)
    verdicts = await grade_exercise(context, ANA, exercise_id, answers)
    assert {verdict.correct for verdict in verdicts} == {None}
    with context.sessions() as session:
        [unscored] = practice.history(session, ANA, "eo")
    assert unscored.score is None, "it doesn't count"


async def test_an_answer_the_model_skipped_is_not_called_wrong(
    context: AppContext, models: FakeModels
):
    models.replies = [PLAN, LOOKUPS, FOUND_IT, DRAFT]
    exercise_id, _, _ = await make(context)
    models.replies = [{"items": [judge(2, correct=True)]}]
    answers = ["Kato estas granda", "La domo estas granda", "La katoj estas granda"]
    verdicts = await grade_exercise(context, ANA, exercise_id, answers)
    assert [verdict.correct for verdict in verdicts] == [True, True, None]
    assert "couldn't be checked" in verdicts[2].explanation


@pytest.mark.parametrize("corrected", ["la katoj estas granda.", ""])
async def test_a_model_that_contradicts_itself_is_not_believed(
    context: AppContext, models: FakeModels, corrected: str
):
    models.replies = [PLAN, LOOKUPS, FOUND_IT, DRAFT]
    exercise_id, _, _ = await make(context)
    models.replies = [{"items": [judge(3, correct=False, corrected=corrected)]}]
    answers = ["Kato estas granda", "Domo estas granda", "La katoj estas granda"]
    verdicts = await grade_exercise(context, ANA, exercise_id, answers)
    assert [verdict.correct for verdict in verdicts] == [True, True, None]
    assert verdicts[2].expected == "Katoj estas granda."


async def test_a_word_in_another_form_is_explained(context: AppContext):
    exercise_id, _, _ = await make(context, "word_review")
    verdicts = await grade_exercise(context, ANA, exercise_id, ["estas", "katoj", "domo"])
    assert [verdict.correct for verdict in verdicts] == [True, False, False]
    assert "needs another form" in verdicts[1].explanation
    assert verdicts[2].explanation == ""


async def test_a_word_review_is_graded_and_scheduled_by_code(
    context: AppContext, models: FakeModels
):
    exercise_id, content, _ = await make(context, "word_review")
    answers = [task.answers[0].upper() for task in content.tasks]
    verdicts = await grade_exercise(context, ANA, exercise_id, answers)
    assert all(verdict.correct for verdict in verdicts)
    assert models.prompts == []
    with context.sessions() as session:
        started, _ = vocabulary.count_words(session, ANA, "eo")
    assert started == len(content.tasks)


async def test_a_failing_model_never_hides_what_was_found(context: AppContext, models: FakeModels):
    """The Retrieval agent keeps the results it got before the model failed."""
    models.replies = [PLAN, LOOKUPS]
    _, _, trace = await make(context)
    tools = [tool for agent, tool in steps(trace, "tool") if agent == "retrieval"]
    assert len(tools) == 3, "nothing was looked up twice"
    errors = [step.detail["error"] for step in trace if "error" in step.detail]
    assert errors == [str(ModelError("There is no model."))]


# --- Answering questions ---------------------------------------------------------------------


async def test_an_answer_comes_with_the_notes_behind_it(context: AppContext, models: FakeModels):
    models.replies = [{"answer": "Add -j.", "used": ["plural", "made-up"]}]
    answer, passages = await ask(context, ANA, "eo", "How do I make a noun plural?")
    assert answer == "Add -j."
    assert [passage["key"] for passage in passages] == ["plural"]
    assert "Add -j to make a noun plural" in models.prompts[0], "the model sees the notes"


async def test_an_answer_without_a_note_behind_it_is_not_shown(
    context: AppContext, models: FakeModels
):
    models.replies = [{"answer": "The capital of France is Paris.", "used": []}]
    assert await ask(context, ANA, "eo", "What is the capital of France?") == (NOT_COVERED, [])


async def test_without_a_model_the_closest_notes_are_shown(context: AppContext):
    answer, passages = await ask(context, ANA, "eo", "How do I make a noun plural?")
    assert answer == ""
    assert "plural" in [passage["key"] for passage in passages]
