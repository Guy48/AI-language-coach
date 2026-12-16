import pytest

from coach.config import get_settings
from coach.evaluation import retrieval
from coach.evaluation.local_models import GenerationCase, Sentence, find_problems, load_cases
from coach.languages.pack import load_packs
from coach.rag.techniques import load_sources, parse_techniques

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


def test_retrieval_questions_point_at_real_documents():
    """Catches a renamed note or a typo without needing anything installed."""
    settings = get_settings()
    sources = load_sources(settings.content_dir / "sources.yaml")
    markdown = settings.techniques_file.read_text(encoding="utf-8")
    core = {f"research/{source.id}" for source in sources}
    core |= {f"techniques/{t.key}" for t in parse_techniques(markdown, sources)}

    for pack in load_packs(settings.languages_dir).values():
        cases = retrieval.load_cases(
            settings.evals_dir / "retrieval_cases.yaml", pack.folder / "retrieval_cases.yaml"
        )
        known = core | {f"grammar/{note.key}" for note in pack.grammar}
        wanted = {key for case in [*cases.development, *cases.held_out] for key in case.find}
        assert {key for key in wanted - known if not key.startswith("vocabulary/")} == set()
        asked = [case.ask for case in [*cases.development, *cases.held_out]]
        assert len(asked) == len(set(asked))
