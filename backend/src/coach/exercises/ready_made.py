"""Exercises made without a language model."""

import re
from itertools import islice

from sqlalchemy import select
from sqlalchemy.orm import Session

from coach.db.models import LearnerWord, Lexeme, WordForm
from coach.exercises.content import Content, Task
from coach.exercises.grading import normalize, without_accents, without_circumflexes
from coach.languages.importers import CONTENT_POS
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


def word_review(session: Session, learner_id: int, language: str, words: int) -> Content:
    """Gap-fill sentences for the words that are due, then for new ones."""
    due = [word.lexeme for word in vocabulary.due_words(session, learner_id, language)]
    new = vocabulary.suggest_new_words(session, learner_id, language)
    # Some words have no sentence to practise with. This goes on until there are enough tasks.
    found = (_gap_task(session, learner_id, lexeme) for lexeme in [*due, *new])
    tasks = list(islice(filter(None, found), words))
    if not tasks:
        raise NotReadyError("There are no words to review yet.")
    return Content(
        intro=(
            "Type the missing word in each sentence, in the form that fits. If you've met the word "
            "before, you only see what it means."
        ),
        tasks=tasks,
    )


def _gap_task(session: Session, learner_id: int, lexeme: Lexeme) -> Task | None:
    """A sentence with a gap for the word, or None if no sentence has the word exactly once."""
    forms = "|".join(re.escape(form) for form in _own_forms(session, lexeme))
    word = re.compile(rf"(?<!\w)({forms})(?!\w)", re.IGNORECASE)
    usable = [
        (parts, sentence.translation)
        for sentence in knowledge.find_sentences(session, lexeme.id)
        if len(parts := word.split(sentence.text)) == 3  # before, the word, after
        and _has_the_right_capital(lexeme, *parts[:2])
    ][:SENTENCES_TO_ROTATE]
    if not usable:
        return None
    progress = session.get(LearnerWord, (learner_id, lexeme.id))
    # A different sentence each time, so the word is met in varied contexts.
    turn = progress.reviews if progress else 0
    (before, answer, after), translation = usable[turn % len(usable)]
    # The basic form is often the answer, so only a new word shows it.
    help = f"Meaning: {lexeme.gloss}" if progress else f"New word: {lexeme.lemma} = {lexeme.gloss}"
    return Task(
        prompt=f"{before}{GAP}{after}",
        hint=f"{translation}\n{help}",
        answers=[answer],
        word_id=lexeme.id,
    )


def _has_the_right_capital(lexeme: Lexeme, before: str, answer: str) -> bool:
    """In German, "weg" means "away" and "Weg" is a path. Only the first word can be either."""
    is_first = not re.search(r"\w", before)
    return is_first or answer[0].isupper() == lexeme.lemma[0].isupper()


def _own_forms(session: Session, lexeme: Lexeme) -> set[str]:
    """The basic form, and the forms that no other word has.

    "Creo" is left out for "crear" (to create), because it usually means "I think".
    """
    forms = word_forms(session, lexeme.id)
    # With a join, SQLite would go through the whole language first. This is 200 times faster.
    same_language = select(Lexeme.id).where(
        Lexeme.id == WordForm.lexeme_id, Lexeme.language == lexeme.language
    )
    shared = select(WordForm.form).where(
        WordForm.form.in_(forms), WordForm.lexeme_id != lexeme.id, same_language.exists()
    )
    return forms - set(session.scalars(shared)) | {lexeme.lemma.lower()}


def word_forms(session: Session, lexeme_id: int) -> set[str]:
    return set(session.scalars(select(WordForm.form).where(WordForm.lexeme_id == lexeme_id)))


def other_forms(session: Session, lexeme_id: int, answer: str) -> set[str]:
    """The forms of a word that are wrong where `answer` is right.

    An accent can make another form: "hablo" is "I speak", and "habló" is "he spoke". But the
    dictionary also lists spellings without their accent, such as "dia" for "día". Those only
    come with a basic form, or with a word that never changes. A circumflex never makes another
    form: "plaît" and "plait" are both right in French.
    """
    lexeme = session.get_one(Lexeme, lexeme_id)
    changes = lexeme.pos in CONTENT_POS.values() and normalize(answer) != normalize(lexeme.lemma)
    simplify = without_circumflexes if changes else without_accents
    forms = word_forms(session, lexeme_id)
    return {form for form in forms if simplify(form) != simplify(answer)}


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
