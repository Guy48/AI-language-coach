"""The real notes, papers and evaluation questions. Every folder in languages/ is checked."""

import pytest

from coach.config import Settings
from coach.evaluation import grading, retrieval
from coach.exercises import grading as rules
from coach.exercises.catalog import CATALOG
from coach.exercises.content import Task
from coach.exercises.ready_made import lesson_from_note
from coach.languages.pack import LanguagePack, load_packs
from coach.rag.techniques import load_research

REAL = Settings()
PACKS = load_packs(REAL.languages_dir)


@pytest.mark.parametrize("pack", PACKS.values(), ids=PACKS)
def test_every_note_has_enough_examples_to_practise_with(pack: LanguagePack):
    for note in pack.grammar:
        assert len(lesson_from_note(note.text)[1]) >= 3, f"{note.key} needs more examples"


@pytest.mark.parametrize("pack", PACKS.values(), ids=PACKS)
def test_every_language_can_greet(pack: LanguagePack):
    assert "{name}" in pack.greeting


def test_every_technique_and_exercise_cites_papers_that_exist():
    research = load_research(REAL.content_dir / "techniques.yaml")
    assert len(research.techniques) == 10
    assert all(technique.sources for technique in research.techniques.values())
    cited = {source.id for item in research.techniques.values() for source in item.sources}
    assert cited == research.sources.keys()
    for exercise in CATALOG.values():
        assert exercise.source_id in research.sources
        assert set(exercise.techniques) <= research.techniques.keys()


def test_search_questions_point_at_real_documents():
    research = load_research(REAL.content_dir / "techniques.yaml")
    known = {f"research/{id}" for id in research.sources}
    known |= {f"techniques/{key}" for key in research.techniques}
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
