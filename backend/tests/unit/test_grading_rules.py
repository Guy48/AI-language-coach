"""The answers that code grades without a model."""

import pytest

from coach.exercises import grading as rules
from coach.exercises.content import Task, Verdict


def grade_word(expected: str, answer: str, other_forms: set[str] | None = None) -> Verdict:
    """Grade a gap in a word review, where code always decides."""
    verdict = rules.grade(Task(prompt="", answers=[expected], word_id=1), answer, other_forms or ())
    assert verdict
    return verdict


@pytest.mark.parametrize("answer", ["", "   ", "?!"])
def test_a_blank_answer_is_wrong(answer: str):
    verdict = grade_word("gato", answer)
    assert (verdict.correct, verdict.category, verdict.recall) == (False, "blank", "again")


@pytest.mark.parametrize("answer", ["El gato duerme.", "  el GATO   duerme", "¡El gato duerme!"])
def test_capitals_punctuation_and_spaces_dont_matter(answer: str):
    verdict = grade_word("El gato duerme.", answer)
    assert (verdict.correct, verdict.explanation, verdict.recall) == (True, "", "good")


@pytest.mark.parametrize(
    ("expected", "answer"), [("groß", "gross"), ("J'ai faim", "j’ai faim"), ("sœur", "soeur")]
)
def test_other_ways_to_type_a_letter_are_fine(expected: str, answer: str):
    assert grade_word(expected, answer).correct


@pytest.mark.parametrize(("expected", "answer"), [("año", "ano"), ("canción", "cancion")])
def test_a_missing_accent_is_right_but_pointed_out(expected: str, answer: str):
    verdict = grade_word(expected, answer)
    assert (verdict.correct, verdict.expected, verdict.recall) == (True, expected, "hard")
    assert verdict.explanation == "Right, but check the accents."


@pytest.mark.parametrize(
    ("expected", "answer"),
    [("tengo", "tienes"), ("große", "größer"), ("hablo", "habló"), ("habló", "hablo")],
)
def test_another_form_of_the_word_is_wrong(expected: str, answer: str):
    verdict = grade_word(expected, answer, other_forms={expected, answer})
    assert (verdict.correct, verdict.recall) == (False, "hard"), "they did remember the word"
    assert "another form" in verdict.explanation


def test_another_word_is_wrong():
    verdict = grade_word("tengo", "casa", other_forms={"tengo", "tienes"})
    assert (verdict.correct, verdict.expected, verdict.recall) == (False, "tengo", "again")


def test_a_sentence_can_have_many_right_answers():
    task = Task(prompt="Translate: I'm hungry", answers=["Tengo hambre", "Estoy hambriento"])
    for answer in task.answers:
        verdict = rules.grade(task, answer)
        assert verdict and verdict.correct
    assert rules.grade(task, "Yo tengo hambre") is None, "only a model can tell"


def test_an_accent_in_a_sentence_is_left_to_the_model():
    task = Task(prompt="Translate: She spoke", answers=["Ella habló"])
    assert rules.grade(task, "Ella hablo") is None, "this says 'she I speak'"
