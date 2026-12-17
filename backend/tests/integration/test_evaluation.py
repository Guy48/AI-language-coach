"""The evaluations, with a fake model and a tiny language."""

from pathlib import Path

import pytest

from coach.context import AppContext
from coach.evaluation import grading, retrieval
from tests.fakes.models import FakeModels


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
