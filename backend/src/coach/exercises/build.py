"""Making exercises without a language model."""

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from coach.db.models import LearnerWord, Lexeme, WordForm
from coach.exercises.content import Content, Draft, Task
from coach.exercises.grading import normalize
from coach.languages.importers import tokenize
from coach.services import knowledge, vocabulary
from coach.services.errors import NotReadyError

WORDS_PER_REVIEW = 5
TASKS_FROM_NOTE = 5
GAP = "____"
# Enough for a word to come back many times before a sentence repeats.
SENTENCES_TO_ROTATE = 20

# The two ways grammar notes write an example, described in languages/README.md:
# "Tengo hambre" is "I'm hungry", and "Tengo hambre" (I'm hungry).
EXAMPLE = re.compile(r'"([^"]+)" (?:(?:is|means) "([^"]+)"|\(([^)]+)\))')
# Common mistake: ... "soy en Madrid" ... The right form is "estoy en Madrid".
MISTAKE = re.compile(r'^Common mistake:[^"]*"([^"]+)".*The \w+ form is "([^"]+)"', re.MULTILINE)


def build_word_review(session: Session, learner_id: int, language: str) -> Content:
    """Gap-fill sentences for the words that are due, then for new ones."""
    due = vocabulary.due_words(session, learner_id, language, WORDS_PER_REVIEW)
    new = vocabulary.suggest_new_words(
        session, learner_id, language, 2 * (WORDS_PER_REVIEW - len(due))
    )
    tasks = []
    for lexeme in [*(row.lexeme for row in due), *new]:
        if len(tasks) < WORDS_PER_REVIEW and (task := _gap_task(session, learner_id, lexeme)):
            tasks.append(task)
    if not tasks:
        raise NotReadyError("There are no words to review yet.")
    return Content(intro="Type the missing word in each sentence.", tasks=tasks)


def _gap_task(session: Session, learner_id: int, lexeme: Lexeme) -> Task | None:
    forms = _own_forms(session, lexeme)
    usable = [
        sentence
        for sentence in knowledge.find_sentences(session, lexeme.id, SENTENCES_TO_ROTATE)
        if sum(token in forms for token in tokenize(sentence.text)) == 1
    ]
    if not usable:
        return None
    progress = session.get(LearnerWord, (learner_id, lexeme.id))
    # A different sentence each time, so the word is met in varied contexts.
    sentence = usable[(progress.reviews if progress else 0) % len(usable)]
    answer = next(token for token in tokenize(sentence.text) if token in forms)
    gapped = re.sub(
        rf"(?<!\w){re.escape(answer)}(?!\w)", GAP, sentence.text, count=1, flags=re.IGNORECASE
    )
    meaning = f"{lexeme.lemma} = {lexeme.gloss}" if progress is None else lexeme.gloss
    label = "New word: " if progress is None else "Meaning: "
    return Task(
        prompt=gapped,
        hint=f"{sentence.translation}\n{label}{meaning}",
        answers=[answer],
        word_id=lexeme.id,
    )


def _own_forms(session: Session, lexeme: Lexeme) -> set[str]:
    """Forms that can't be mistaken for another word, unlike "sé" (I know, or be!)."""
    forms = word_forms(session, lexeme.id)
    shared = (
        select(WordForm.form)
        .join(Lexeme, Lexeme.id == WordForm.lexeme_id)
        .where(Lexeme.language == lexeme.language, Lexeme.id != lexeme.id, WordForm.form.in_(forms))
    )
    return forms - set(session.scalars(shared))


def word_forms(session: Session, lexeme_id: int) -> set[str]:
    return set(session.scalars(select(WordForm.form).where(WordForm.lexeme_id == lexeme_id)))


def tasks_from_note(note: str) -> list[Task]:
    """Practice taken straight from a grammar note, for when no model can write any."""
    tasks = [
        Task(prompt=f"Translate: {quoted or bracketed}", answers=[answer])
        for answer, quoted, bracketed in EXAMPLE.findall(note)
    ]
    tasks += [
        Task(prompt=f"Correct this: {wrong}", answers=[right])
        for wrong, right in MISTAKE.findall(note)
    ]
    return tasks


def lesson_from_note(note: str) -> tuple[str, list[Task]]:
    """The rule at the top of a note, and tasks from the examples further down."""
    rule, _, _ = note.partition("\n\n")
    tasks = tasks_from_note(note)
    hidden = [task for task in tasks if task.answers[0].casefold() not in rule.casefold()]
    return rule, (hidden or tasks)[:TASKS_FROM_NOTE]


def find_problems(
    session: Session, language: str, draft: Draft, allowed_ids: set[str]
) -> list[str]:
    """Why a generated exercise can't be used, in words the agent can act on.

    Code can't prove that a sentence is right, but it catches the usual failures: the wrong
    language, the answer given away, too few tasks, and papers that were never retrieved.
    """
    problems = []
    if not draft.intro.strip():
        problems.append("intro is empty.")
    if not 3 <= len(draft.tasks) <= 6:
        problems.append(f"There are {len(draft.tasks)} tasks. Write 4.")
    seen = set()
    for number, task in enumerate(draft.tasks, start=1):
        english = task.english.strip()
        if not english or not any(answer.strip() for answer in task.answers):
            problems.append(f"Task {number} needs an English sentence and at least one answer.")
            continue
        if english.casefold() in seen:
            problems.append(f"Task {number} repeats an earlier sentence.")
        seen.add(english.casefold())
        for answer in task.answers:
            if answer.casefold() in english.casefold():
                problems.append(f"Task {number} gives its answer away.")
            elif normalize(answer) in normalize(draft.intro):
                problems.append(
                    f"The intro contains the answer to task {number}. Use another example there."
                )
            elif knowledge.known_share(session, language, answer) < 0.5:
                problems.append(
                    f"Task {number}: “{answer}” doesn't look like the language being learned."
                )
    unknown = set(draft.source_ids) - allowed_ids
    if unknown:
        problems.append(f"These source_ids were not given to you: {', '.join(sorted(unknown))}.")
    elif not draft.source_ids:
        problems.append("Cite at least one source_id for the tip.")
    return problems
