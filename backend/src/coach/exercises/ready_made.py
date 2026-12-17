"""Exercises made without a language model."""

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from coach.db.models import LearnerWord, Lexeme, WordForm
from coach.exercises.content import Content, Task
from coach.exercises.grading import normalize, without_accents
from coach.languages.importers import CONTENT_POS, tokenize
from coach.services import knowledge, vocabulary
from coach.services.errors import NotReadyError

TASKS = 5
GAP = "____"
# Enough for a word to come back many times before a sentence repeats.
SENTENCES_TO_ROTATE = 20

# Grammar notes write examples in two ways, described in languages/README.md:
# "Tengo hambre" is "I'm hungry", and "Tengo hambre" (I'm hungry).
EXAMPLE = re.compile(r'"([^"]+)" (?:(?:is|means) "([^"]+)"|\(([^)]+)\))')
# Common mistake: ... as in "hablé" for "I will speak". The right form is "hablaré".
MISTAKE = re.compile(
    r'^Common mistake:.*?(?:as in|saying) "([^"]+)"(?: for "([^"]+)")?.*The \w+ form is "([^"]+)"',
    re.MULTILINE,
)


def word_review(session: Session, learner_id: int, language: str) -> Content:
    """Gap-fill sentences for the words that are due, then for new ones."""
    due = vocabulary.due_words(session, learner_id, language, TASKS)
    new = vocabulary.suggest_new_words(session, learner_id, language, 2 * TASKS)
    tasks = []
    for lexeme in [*(row.lexeme for row in due), *new]:
        if len(tasks) < TASKS and (task := _gap_task(session, learner_id, lexeme)):
            tasks.append(task)
    if not tasks:
        raise NotReadyError("There are no words to review yet.")
    return Content(
        intro=(
            "Type the missing word in each sentence. Below it you see the basic form, which often "
            "has to change to fit."
        ),
        tasks=tasks,
    )


def _gap_task(session: Session, learner_id: int, lexeme: Lexeme) -> Task | None:
    forms = _own_forms(session, lexeme)
    usable = [
        sentence
        for sentence in knowledge.find_sentences(session, lexeme.id, SENTENCES_TO_ROTATE)
        if sum(token in forms for token in tokenize(sentence.text, forms)) == 1
    ]
    if not usable:
        return None
    progress = session.get(LearnerWord, (learner_id, lexeme.id))
    # A different sentence each time, so the word is met in varied contexts.
    sentence = usable[(progress.reviews if progress else 0) % len(usable)]
    form = next(token for token in tokenize(sentence.text, forms) if token in forms)
    before, answer, after = re.split(
        rf"(?<!\w)({re.escape(form)})(?!\w)", sentence.text, maxsplit=1, flags=re.IGNORECASE
    )
    label = "Meaning" if progress else "New word"
    return Task(
        prompt=f"{before}{GAP}{after}",
        hint=f"{sentence.translation}\n{label}: {lexeme.lemma} = {lexeme.gloss}",
        answers=[answer],
        word_id=lexeme.id,
    )


def _own_forms(session: Session, lexeme: Lexeme) -> set[str]:
    """The basic form, and the forms that no other word has.

    "Creo" is left out for "crear" (to create), because it usually means "I think".
    """
    forms = word_forms(session, lexeme.id)
    shared = (
        select(WordForm.form)
        .join(Lexeme, Lexeme.id == WordForm.lexeme_id)
        .where(Lexeme.language == lexeme.language, Lexeme.id != lexeme.id, WordForm.form.in_(forms))
    )
    return forms - set(session.scalars(shared)) | {lexeme.lemma.lower()}


def word_forms(session: Session, lexeme_id: int) -> set[str]:
    return set(session.scalars(select(WordForm.form).where(WordForm.lexeme_id == lexeme_id)))


def other_forms(session: Session, lexeme_id: int, answer: str) -> set[str]:
    """The forms of a word that are wrong where `answer` is right.

    An accent can make another form: "hablo" is "I speak", and "habló" is "he spoke". But the
    dictionary also lists spellings without their accent, such as "dia" for "día". Those only
    come with a basic form, or with a word that never changes.
    """
    lexeme = session.get_one(Lexeme, lexeme_id)
    forms = word_forms(session, lexeme_id)
    if lexeme.pos in CONTENT_POS.values() and normalize(answer) != normalize(lexeme.lemma):
        return forms
    return {form for form in forms if without_accents(form) != without_accents(answer)}


def lesson_from_note(note: str) -> tuple[str, list[Task]]:
    """The rule at the top of a note, and tasks from the examples below it."""
    rule, _, rest = note.partition("\n\n")
    tasks = [
        Task(prompt=f"Translate: {quoted or bracketed}", answers=[answer])
        for answer, quoted, bracketed in EXAMPLE.findall(rest)
    ]
    tasks += [
        Task(prompt=f"Correct this: {wrong}", hint=meaning, answers=[right])
        for wrong, meaning, right in MISTAKE.findall(rest)
    ]
    return rule, tasks[:TASKS]


def sentences_to_understand(session: Session, word_ids: list[int]) -> list[Task]:
    sentences = {
        sentence.id: sentence
        for word_id in word_ids
        for sentence in knowledge.find_sentences(session, word_id, limit=1)
    }
    return [
        Task(prompt=f"What does this mean? {sentence.text}", answers=[sentence.translation])
        for sentence in list(sentences.values())[:TASKS]
    ]
