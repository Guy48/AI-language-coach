"""The test cases have to make sense before a score means anything."""

from pathlib import Path

import pytest

from coach.config import Settings
from coach.context import AppContext
from coach.evaluation import grading, retrieval
from coach.exercises import grading as rules
from coach.exercises.content import Task
from coach.languages.pack import load_packs
from coach.rag.techniques import load_research
from tests.fake_models import FakeModels

REAL = Settings()


def test_search_questions_point_at_real_documents():
    research = load_research(REAL.content_dir / "techniques.yaml")
    known = {f"research/{source.id}" for source in research.sources}
    known |= {f"techniques/{technique.key}" for technique in research.techniques}
    for code, pack in load_packs(REAL.languages_dir).items():
        cases = retrieval.load_cases(
            REAL.evals_dir / "retrieval_cases.yaml",
            REAL.languages_dir / code / "retrieval_cases.yaml",
        )
        wanted = {key for case in [*cases.development, *cases.held_out] for key in case.find}
        assert wanted <= known | {f"grammar/{note.key}" for note in pack.grammar}


def test_grading_answers_are_balanced_and_need_a_model():
    for path in REAL.languages_dir.glob("*/grading_cases.yaml"):
        cases = grading.load_cases(path)
        assert sum(case.correct for case in cases) * 2 == len(cases)
        for case in cases:
            assert rules.grade(Task(prompt="", answers=[case.reference]), case.answer) is None


@pytest.mark.anyio
async def test_grading_is_compared_with_the_labels(context: AppContext, models: FakeModels):
    item = {"explanation": "Fine.", "correct": True, "corrected": "", "category": "grammar"}
    models.replies = [{"items": [item | {"number": 1}, item | {"number": 2}]}]
    cases = [
        grading.Case(english="Cats.", reference="Katoj.", answer="La katoj.", correct=True),
        grading.Case(english="A cat.", reference="Kato.", answer="Domo.", correct=False),
    ]
    graded = await grading.evaluate(context, cases, "eo")
    assert [result.agrees for result in graded] == [True, False]
    assert "**1 of 2 graded correctly** by test." in grading.to_markdown(graded, "test")


def test_the_search_report(context: AppContext, tmp_path: Path):
    case = retrieval.Case(ask="plural nouns", find=["grammar/plural"])
    cases = retrieval.Cases(development=[case], held_out=[case])
    with context.sessions() as session:
        report = retrieval.compare(session, context.embedder, cases, "eo")
    assert "| hybrid | 100% | 100% |" in report
