"""Checking answers that code can judge with certainty."""

import re
import unicodedata
from collections.abc import Collection

from coach.exercises.content import Task, Verdict


def normalize(text: str) -> str:
    """Ignore capitals, punctuation and extra spaces."""
    return " ".join(re.sub(r"[^\w\s'’-]", " ", text.casefold()).split())


def without_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", normalize(text))
    return "".join(letter for letter in decomposed if not unicodedata.combining(letter))


def grade(task: Task, answer: str, other_forms: Collection[str] = ()) -> Verdict | None:
    """Judge an answer, or return None when it takes language skill to tell."""
    expected = task.answers[0]
    given = normalize(answer)
    if not given:
        return Verdict(correct=False, expected=expected, category="blank", recall="again")
    accepted = {normalize(text) for text in task.answers}
    if given in accepted:
        return Verdict(correct=True, expected=answer.strip(), recall="good")
    for text in task.answers:
        if without_accents(given) == without_accents(text):
            return Verdict(
                correct=True,
                expected=text,
                explanation="Right, but check the accents.",
                category="spelling",
                recall="hard",
            )
    if task.word_id is None:
        return None  # there are many ways to translate a sentence
    if given in other_forms:
        return Verdict(
            correct=False,
            expected=expected,
            explanation="That's the right word, but this sentence needs another form of it.",
            recall="hard",
        )
    return Verdict(correct=False, expected=expected, category="vocabulary", recall="again")
