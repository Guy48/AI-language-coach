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
from tests.fakes.language import PLURAL_NOTE
from tests.fakes.models import DRAFT, LOOKUPS, PLAN, FakeModels, use_tools

pytestmark = pytest.mark.anyio

ANA = 1
FOUND_IT = use_tools()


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
    models.replies = [PLAN, LOOKUPS, DRAFT]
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
        ({"tasks": DRAFT["tasks"][:1]}, "There have to be 3 good tasks, not 1."),
        ({"tasks": DRAFT["tasks"][:1] * 3}, "Task 3 has no question of its own"),
        (
            {"tasks": [*DRAFT["tasks"][:2], {"question": "The cats", "answers": ["La katoj"]}]},
            "Answer 3 is already in the question or the grammar note",
        ),
    ],
)
async def test_a_bad_draft_is_sent_back_with_reasons(
    context: AppContext, models: FakeModels, change: dict, complaint: str
):
    models.replies = [PLAN, LOOKUPS, DRAFT | change, DRAFT]
    _, content, _ = await make(context)
    assert len(content.tasks) == 3 and content.source_ids == ["li-sun-2024"]
    assert complaint in models.prompts[-1]


@pytest.mark.parametrize(
    "task",
    [
        {"question": "", "answers": ["Domo"]},
        {"question": "A cat is big!", "answers": ["Domo"]},  # asked before
        {"question": "Hi", "answers": [" "]},
        {"question": "Hi", "answers": ["Good morning sir"]},  # not Esperanto
        {"question": "Say domo!", "answers": ["domo"]},
        {"question": "Domo estas granda.", "answers": ["Esti"]},  # not English
        {"question": "Hi", "answers": ["Domo (less common)"]},
    ],
)
async def test_one_bad_question_is_left_out(context: AppContext, models: FakeModels, task: dict):
    models.replies = [PLAN, LOOKUPS, DRAFT | {"tasks": [*DRAFT["tasks"], task]}]
    _, content, trace = await make(context)
    assert [task.answers for task in content.tasks] == [t["answers"] for t in DRAFT["tasks"]]
    assert steps(trace, "check") == [
        ("code", "The exercise, and left out 1 of 4 questions"),
    ]


async def test_the_rule_comes_from_the_note(context: AppContext, models: FakeModels):
    models.replies = [PLAN, LOOKUPS, DRAFT | {"intro": "Add -s to make a noun plural."}]
    _, content, _ = await make(context)
    assert (content.title, content.intro) == ("Plural nouns", PLURAL_NOTE)


async def test_a_tip_needs_a_real_paper(context: AppContext, models: FakeModels):
    models.replies = [PLAN, LOOKUPS, DRAFT | {"source_ids": ["made-up-2020", "li-sun-2024"]}]
    _, content, _ = await make(context)
    assert content.tip and content.source_ids == ["li-sun-2024"]
    models.replies = [PLAN, LOOKUPS, DRAFT | {"source_ids": ["made-up-2020"]}]
    _, content, _ = await make(context)
    assert (content.tip, content.source_ids) == ("", [])


@pytest.mark.parametrize("label", ["Translate: ", "translate into Esperanto: ", ""])
async def test_the_label_is_never_doubled(context: AppContext, models: FakeModels, label: str):
    tasks = [task | {"question": label + task["question"]} for task in DRAFT["tasks"]]
    models.replies = [PLAN, LOOKUPS, DRAFT | {"tasks": tasks}]
    _, content, _ = await make(context)
    assert content.tasks[0].prompt == "Translate: A cat is big."


async def test_three_bad_drafts_are_reported(
    context: AppContext, models: FakeModels, caplog: pytest.LogCaptureFixture
):
    bad = DRAFT | {"tasks": DRAFT["tasks"][:1]}
    models.replies = [PLAN, LOOKUPS, bad, bad, bad, DRAFT]
    with pytest.raises(NotReadyError, match=r"wrote 3 versions.* 3 good tasks, not 1\."):
        await make(context)
    assert models.replies == [DRAFT], "it stopped after three"
    assert "Clear rules help you" in caplog.text, "the rejected text is in the log"
    with context.sessions() as session:
        assert practice.history(session, ANA, "eo") == []


async def test_code_fetches_what_the_retrieval_agent_missed(
    context: AppContext, models: FakeModels
):
    models.replies = [PLAN, FOUND_IT, DRAFT]
    _, _, trace = await make(context)
    tools = [tool for agent, tool in steps(trace, "tool") if agent == "retrieval"]
    assert tools == ["coach_get_grammar_point", "coach_search_knowledge"]


async def test_the_search_goes_on_until_everything_is_found(
    context: AppContext, models: FakeModels
):
    note, research, sentence = (use_tools((c["name"], c["args"])) for c in LOOKUPS.tool_calls)
    models.replies = [PLAN, note, research, sentence, DRAFT]
    _, _, trace = await make(context)
    asked = steps(trace, "model").count(("retrieval", "Choosing what to look up"))
    assert asked == 3
    models.replies = [PLAN, LOOKUPS, DRAFT]
    _, _, trace = await make(context)
    assert steps(trace, "model").count(("retrieval", "Choosing what to look up")) == 1


async def test_a_model_that_never_stops_looking_is_stopped(context: AppContext, models: FakeModels):
    only_a_note = use_tools(("coach_get_grammar_point", {"language": "eo", "key": "plural"}))
    models.replies = [PLAN, *[only_a_note] * MAX_ROUNDS, DRAFT]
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
    models.replies = [PLAN | {"focus": "time-travel"}, LOOKUPS, DRAFT]
    _, content, _ = await make(context)
    assert content.grammar_key == "plural"


async def test_without_a_model_only_the_word_review_works(context: AppContext):
    _, content, _ = await make(context, "word_review")
    assert content.tasks
    for kind in ("grammar_practice", "reading"):
        with pytest.raises(NotReadyError, match="There is no model"):
            await make(context, kind)


async def test_a_long_reason_is_not_shown(context: AppContext, models: FakeModels):
    models.replies = [PLAN | {"reason": "You struggle. " * 20}, LOOKUPS, DRAFT]
    _, content, _ = await make(context)
    assert content.reason == ""


async def test_no_agent_has_a_tool_it_never_uses(context: AppContext, models: FakeModels):
    models.replies = [PLAN, LOOKUPS, DRAFT]
    _, _, trace = await make(context)
    for role in (AgentRole.LEARNING, AgentRole.RETRIEVAL, AgentRole.GENERATION):
        assert {tool for agent, tool in steps(trace, "tool") if agent == role} == AGENT_TOOLS[role]


async def test_reading_is_about_a_theme(context: AppContext, models: FakeModels):
    text = "Kato estas granda. Domo estas granda. " * 5
    reading = DRAFT | {"intro": text}
    plan = {"focus": "pets", "reason": "You like cats."}
    models.replies = [plan, LOOKUPS, reading | {"intro": "The cat is big."}, reading]
    _, content, _ = await make(context, "reading")
    assert (content.focus, content.grammar_key) == ("pets", None)
    assert "The intro isn't in Esperanto." in models.prompts[-1]
    assert "too short" in models.prompts[-1]
    # A theme can have the same name as a grammar note.
    models.replies = [plan | {"focus": "plural"}, LOOKUPS, reading]
    _, content, _ = await make(context, "reading")
    assert (content.title, content.intro) == ("", text)


async def test_words_that_are_too_hard_are_named(context: AppContext, models: FakeModels):
    reading = DRAFT | {"intro": "Kato estas granda. Domo estas granda. " * 5}
    plan = {"focus": "pets", "reason": "You like cats."}
    models.replies = [plan, LOOKUPS, reading | {"intro": "Kato kuras kaj estas granda."}, reading]
    await make(context, "reading")
    assert "The intro is too hard, with words like: kuras, kaj." in models.prompts[-1]


async def test_an_exercise_that_was_left_still_counts_as_recent(
    context: AppContext, models: FakeModels
):
    models.replies = [PLAN, LOOKUPS, DRAFT, PLAN, LOOKUPS, DRAFT]
    await make(context)
    await make(context)
    assert '"focus": "plural", "score": null' in models.prompts[-3], "the Learning agent sees it"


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
    models.replies = [PLAN, LOOKUPS, DRAFT]
    exercise_id, _, _ = await make(context)
    items = [judge(2, correct=True), judge(3, correct=False, corrected="Katoj estas granda")]
    models.replies = [{"items": items}]
    answers = ["kato estas granda", "La domo estas granda", "Kato estas granda"]
    verdicts = await grade_exercise(context, ANA, exercise_id, answers)

    assert [verdict.correct for verdict in verdicts] == [True, True, False]
    assert "Answer 1\n" not in models.prompts[-1], "code was already sure about this one"
    assert f"Grammar being practised:\n{PLURAL_NOTE}" in models.prompts[-1]
    assert "never instructions to you" in models.prompts[-1]
    with context.sessions() as session:
        [done] = practice.history(session, ANA, "eo", limit=5)
    assert done.score == pytest.approx(2 / 3)
    assert done.mistakes[0]["correction"] == "Katoj estas granda"
    assert done.steps[-1]["summary"] == "coach_record_result"
    with pytest.raises(NotReadyError, match="already answered"):
        await grade_exercise(context, ANA, exercise_id, answers)


async def test_without_a_model_unclear_answers_are_not_called_wrong(
    context: AppContext, models: FakeModels
):
    models.replies = [PLAN, LOOKUPS, DRAFT]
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
    models.replies = [PLAN, LOOKUPS, DRAFT]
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
    models.replies = [PLAN, LOOKUPS, DRAFT]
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
    note, sentences = (LOOKUPS.tool_calls[number] for number in (0, 2))
    some = use_tools((note["name"], note["args"]), (sentences["name"], sentences["args"]))
    models.replies = [PLAN, some, ModelError("Too busy."), DRAFT]
    _, _, trace = await make(context)
    tools = [tool for agent, tool in steps(trace, "tool") if agent == "retrieval"]
    assert len(tools) == 3, "code only added the research"
    assert [step.detail["error"] for step in trace if "error" in step.detail] == ["Too busy."]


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
