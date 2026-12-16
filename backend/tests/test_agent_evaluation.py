"""The evaluation of the agents, with a scripted model in a made-up language."""

import json
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from sqlalchemy import func, select

from coach.config import get_settings
from coach.context import AppContext
from coach.db.models import Learner, LLMCall
from coach.evaluation import agents
from coach.evaluation.agents import Cases, Lab
from coach.exercises import grading
from coach.exercises.content import Fix, Task, Verdict
from coach.languages.pack import load_packs
from coach.llm.base import AssistantMessage, Completion, StopReason, ToolCall, ToolResult
from coach.llm.secrets import MemorySecrets
from coach.services.model_settings import AgentRole, ModelChoice, get_choice
from tests.fake_language import FakeEmbedder
from tests.scripted_provider import ScriptedProvider

pytestmark = pytest.mark.anyio

CASES = Cases.model_validate(
    {
        "learner": {
            "name": "Sam",
            "level": "A1",
            "words": [{"word": "kato", "recall": "again", "day": "2026-11-02"}],
            "answers": [
                {
                    "exercise": "grammar_practice",
                    "focus": "plural",
                    "day": f"2026-11-0{day}",
                    "score": 0,
                    "mistakes": [{"wrong": "du kato", "right": "du katoj"}],
                }
                for day in (3, 4, 5)
            ],
        },
        "questions": [
            {"ask": "What am I weakest at?", "answers": ["plural"]},
            {"ask": "What does my sentence mean?", "answers": ["{easiest_sentence}"]},
        ],
        "grading": [
            {"english": "Cats.", "reference": "Katoj.", "answer": "La katoj.", "correct": True},
            {"english": "A cat.", "reference": "Kato.", "answer": "Domo.", "correct": False},
        ],
        "texts": [
            {
                "task": "Write about cats.",
                "text": "Du kato estas granda.",
                "mistakes": [{"wrong": "kato", "right": ["katoj"]}],
            }
        ],
    }
)


def use_tool(name: str, **arguments) -> Completion:
    calls = (ToolCall("a", name, arguments),)
    return Completion(AssistantMessage("", calls), StopReason.TOOL_CALLS, "scripted")


@pytest.fixture
async def lab(context: AppContext) -> AsyncIterator[Lab]:
    async with agents.open_lab(
        context.installation.settings,
        MemorySecrets(),
        "eo",
        CASES.learner,
        limit=4,
        pause=0,
        embedder=FakeEmbedder(),
    ) as lab:
        yield lab


def script(lab: Lab, monkeypatch: pytest.MonkeyPatch, *replies) -> ScriptedProvider:
    provider = ScriptedProvider(replies)
    monkeypatch.setattr(lab.context.registry, "get", lambda _id: provider)
    return provider


async def test_questions_use_the_tools(
    lab: Lab, context: AppContext, monkeypatch: pytest.MonkeyPatch
):
    provider = script(
        lab,
        monkeypatch,
        use_tool("coach_get_profile", language="es"),
        use_tool("coach_get_profile", language="eo"),
        "It is this.\nAnswer: **Plural.**",
        "Answer: no idea",
    )
    first, second = [result async for result in agents.answer_questions(lab, CASES)]
    assert (first.correct, first.reply, first.requests) == (True, "Plural.", 3)
    assert first.tools == ["coach_get_profile (error)", "coach_get_profile"]
    assert not second.correct
    # The model saw the made-up learner, and how to recover from its mistake.
    results = [m.content for m in provider.requests[2].messages if isinstance(m, ToolResult)]
    assert "Use one of: eo" in results[0]
    assert '"name": "Sam"' in results[1]

    report = agents.questions_to_markdown([first, second], CASES)
    assert "1 of 2 questions" in report
    assert "used 1 of the 8 tools it had. 1 calls returned an error." in report

    with lab.context.sessions() as session:
        assert agents.describe_usage(session).startswith("4 requests to")
    with context.sessions() as session:  # the real data is untouched
        assert "Sam" not in session.scalars(select(Learner.name)).all()
        assert session.scalar(select(func.count()).select_from(LLMCall)) == 0


async def test_a_run_that_stops_early_keeps_its_results(lab: Lab, monkeypatch: pytest.MonkeyPatch):
    look = use_tool("coach_list_grammar", language="eo")
    provider = script(lab, monkeypatch, "Answer: plural", *[look] * 9)
    results, stopped = await agents.collect(agents.answer_questions(lab, CASES), lambda _: None)
    assert [result.correct for result in results] == [True]
    assert stopped == "Reached the limit of 4 requests."
    assert "**Not finished:** 1 more questions." in agents.questions_to_markdown(results, CASES)
    assert len(provider.requests) == 4


async def test_a_limit_also_stops_the_agents(lab: Lab, monkeypatch: pytest.MonkeyPatch):
    """They have a backup for a model that fails, but the limit must not look like a failure."""
    monkeypatch.setattr(agents, "EXERCISES_TO_MAKE", ("grammar_practice",) * 3)
    plan = json.dumps({"focus": "plural", "reason": "It's tricky for you."})
    script(lab, monkeypatch, plan, "", "not json", "not json", plan)
    results, stopped = await agents.collect(agents.make_exercises(lab, CASES), lambda _: None)
    assert (len(results), stopped) == (1, "Reached the limit of 4 requests.")


async def test_one_model_can_be_used_for_everything(context: AppContext):
    choice = ModelChoice("ollama", "tiny")
    async with agents.open_lab(
        context.installation.settings,
        MemorySecrets(),
        "eo",
        CASES.learner,
        limit=1,
        pause=0,
        choice=choice,
        embedder=FakeEmbedder(),
    ) as lab:
        with lab.context.sessions() as session:
            assert {get_choice(session, role) for role in AgentRole} == {choice}


async def test_grading_is_compared_with_the_labels(lab: Lab, monkeypatch: pytest.MonkeyPatch):
    item = {"explanation": "Fine.", "correct": True, "corrected": "", "category": "grammar"}
    fix = {"explanation": "Two.", "category": "grammar"}
    review = {
        "mistakes": [
            {"learner_text": "Du kato", "correction": "Du katoj", **fix},
            {"learner_text": "granda", "correction": "grandaj", **fix},
        ],
        "goals_reached": [],
        "comment": "Good.",
    }
    script(
        lab,
        monkeypatch,
        json.dumps({"items": [{"number": 1, **item}, {"number": 2, **item}]}),
        json.dumps(review),
    )
    right, wrong, text = [result async for result in agents.grade_answers(lab, CASES)]
    assert isinstance(right, agents.Graded) and right.right
    assert isinstance(wrong, agents.Graded) and not wrong.right
    assert isinstance(text, agents.Reviewed)
    assert (len(text.found), [fix.learner_text for fix in text.extra]) == (1, ["granda"])

    report = agents.grading_to_markdown([right, wrong, text], CASES)
    assert "1 of 2 graded correctly" in report
    assert "0 right answers were rejected, 1 wrong answers were accepted" in report
    assert "granda → grandaj: Two. ✗" in report


async def test_made_exercises_are_described(lab: Lab, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(agents, "EXERCISES_TO_MAKE", ("grammar_practice",))
    plan = json.dumps({"focus": "plural", "reason": "It's tricky for you."})
    script(lab, monkeypatch, plan, "", "not json", "still not json")
    [made] = [result async for result in agents.make_exercises(lab, CASES)]
    assert made.backups == 2  # the draft, and then the exercise
    report = agents.exercises_to_markdown([made], CASES)
    assert "`coach_get_grammar_point` language=eo, key=plural" in report
    assert "Chose plural: It's tricky for you." in report


def test_a_fix_must_change_the_planted_mistake():
    def review(wrong: str, right: str) -> agents.Reviewed:
        fix = Fix(learner_text=wrong, correction=right, explanation="", category="")
        verdict = Verdict(correct=False, expected="", fixes=[fix])
        return agents.Reviewed(CASES.texts[0], verdict)

    assert review("Du kato", "Du katoj").found
    assert not review("Du kato", "Tri kato").found
    assert not review("estas", "katoj").found


@pytest.mark.parametrize(
    "path", sorted(get_settings().languages_dir.glob("*/agent_cases.yaml")), ids=str
)
def test_the_cases_make_sense(path: Path):
    cases = agents.load_cases(path)
    [pack] = [p for p in load_packs(path.parent.parent).values() if p.folder == path.parent]
    topics = {note.key for note in pack.grammar}
    practised = {a.focus for a in cases.learner.answers if a.exercise == "grammar_practice"}
    assert practised <= topics

    assert sum(case.correct for case in cases.grading) * 2 == len(cases.grading)
    for case in cases.grading:
        # Otherwise this would test our code and not the model.
        assert grading.grade(Task(prompt="", answers=[case.reference]), case.answer) is None
    for text in cases.texts:
        words = grading.normalize(text.text).split()
        assert all(words.count(mistake.wrong) == 1 for mistake in text.mistakes)
