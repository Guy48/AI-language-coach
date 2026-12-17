"""Checking what the Generation agent wrote, before a learner sees it."""

from sqlalchemy.orm import Session

from coach.exercises.catalog import ExerciseType
from coach.exercises.content import Draft
from coach.exercises.grading import normalize
from coach.languages.pack import LanguagePack
from coach.services import knowledge

FEWEST_TASKS, MOST_TASKS = 3, 6
FEWEST_WORDS_TO_READ = 30
# Readers follow a text when they know nearly all its words. Code doesn't recognise names and
# rare forms, so the limit is a little lower.
KNOWN_WORDS_TO_READ = 0.8
# With fewer known words than this, it's another language.
KNOWN_WORDS_IN_LANGUAGE = 0.5


def check_draft(
    session: Session, language: LanguagePack, exercise: ExerciseType, draft: Draft
) -> tuple[list[Draft.DraftTask], list[str]]:
    """Returns the good tasks, and why the draft can't be used, in words the agent can act on.

    One bad task doesn't spoil an exercise, as long as enough good ones are left.
    """

    def share_known(text: str) -> float:
        known, unknown = knowledge.split_by_known(session, language.code, text)
        return len(known) / max(1, len(known) + len(unknown))

    problems = []
    if not draft.intro.strip():
        problems.append("The intro is empty.")
    elif not exercise.teaches_grammar:
        known, unknown = knowledge.split_by_known(session, language.code, draft.intro)
        length = len(known) + len(unknown)
        share = len(known) / max(1, length)
        if share < KNOWN_WORDS_IN_LANGUAGE:
            problems.append(f"The intro isn't in {language.name}.")
        elif share < KNOWN_WORDS_TO_READ:
            problems.append(f"The intro is too hard, with words like: {', '.join(unknown)}.")
        if length < FEWEST_WORDS_TO_READ:
            problems.append("The intro is too short to ask questions about.")

    good: list[Draft.DraftTask] = []
    bad = []
    for number, task in enumerate(draft.tasks, start=1):
        question = normalize(task.question)
        # Small models add remarks, such as "Ich helfe. (Less common)".
        answers = [a for a in task.answers if normalize(a) and "(" not in a]
        if exercise.teaches_grammar:
            seen = normalize(f"{task.question} {draft.intro}")
            if any(normalize(answer) in seen for answer in answers):
                bad.append(f"The question or the intro gives away answer {number}.")
                continue
            answers = [a for a in answers if share_known(a) >= KNOWN_WORDS_IN_LANGUAGE]
        if not question or question in {normalize(other.question) for other in good}:
            bad.append(f"Task {number} has no question of its own.")
        elif share_known(question) >= KNOWN_WORDS_TO_READ:
            bad.append(f"Question {number} isn't in English.")
        elif not answers:
            written_in = f" in {language.name}" if exercise.teaches_grammar else ""
            bad.append(f"Task {number} has no answer{written_in}.")
        else:
            good.append(Draft.DraftTask(question=task.question, answers=answers))
    if len(good) < FEWEST_TASKS:
        problems += [f"There have to be {FEWEST_TASKS} good tasks, not {len(good)}.", *bad]
    return good[:MOST_TASKS], problems
