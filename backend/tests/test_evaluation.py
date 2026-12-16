import pytest

from coach.config import get_settings
from coach.evaluation.local_models import GenerationCase, Sentence, find_problems, load_cases

PERRO = GenerationCase(word="perro", meaning="dog", level="A1", forms="perr[oa]s?")


def test_the_cases_are_balanced():
    cases = load_cases(get_settings().evals_dir / "local_models.yaml")
    assert sum(case.correct for case in cases.grading) * 2 == len(cases.grading)


@pytest.mark.parametrize(
    ("sentence", "word", "problem"),
    [
        ("El perro corre por el parque.", "perro", None),
        ("Perro que ladra no muerde a la gente.", "perro", None),
        ("El gato corre por el parque.", "perro", "exactly once"),
        ("El perro de mi amigo es un perro grande.", "perro", "exactly once"),
        ("El perro corre por el parque.", "parque", "isn't the target word"),
        ("The perro is in the park with you.", "perro", "doesn't look Spanish"),
        ("El perro.", "perro", "wrong length"),
    ],
)
def test_sentence_checks(sentence: str, word: str, problem: str | None):
    written = Sentence(sentence=sentence, word_used=word, english="The dog runs in the park.")
    problems = find_problems(PERRO, written)
    if problem:
        assert any(problem in found for found in problems)
    else:
        assert problems == []
