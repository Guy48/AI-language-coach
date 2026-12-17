"""Checking what the Generation agent wrote, before a learner sees it."""

from sqlalchemy.orm import Session

from coach.exercises.catalog import ExerciseType
from coach.exercises.content import Draft
from coach.exercises.grading import normalize
from coach.services import knowledge

FEWEST_TASKS, MOST_TASKS = 3, 6
# Readers follow a text when they know nearly all its words. Code doesn't recognise names and
# rare forms, so the limit is a little lower.
KNOWN_WORDS_TO_READ = 0.8
KNOWN_WORDS_TO_ANSWER = 0.5


def find_problems(
    session: Session, language: str, exercise: ExerciseType, draft: Draft, allowed_ids: set[str]
) -> list[str]:
    """Why a draft can't be used, in words that the agent can act on."""
    problems = []
    if not FEWEST_TASKS <= len(draft.tasks) <= MOST_TASKS:
        problems.append(f"Write {FEWEST_TASKS} to {MOST_TASKS} tasks.")
    if not exercise.teaches_grammar and (
        knowledge.known_share(session, language, draft.intro) < KNOWN_WORDS_TO_READ
    ):
        problems.append("The text is too hard, or in the wrong language. Use common words.")

    if not draft.intro.strip():
        problems.append("The intro is empty.")
    questions = {normalize(task.question) for task in draft.tasks}
    if "" in questions or len(questions) < len(draft.tasks):
        problems.append("Give every task a question of its own.")

    for number, task in enumerate(draft.tasks, start=1):
        if not normalize(" ".join(task.answers)):
            problems.append(f"Task {number} needs an answer.")
        if exercise.teaches_grammar:
            for answer in task.answers:
                if normalize(answer) in normalize(f"{task.question} {draft.intro}"):
                    problems.append(f"The question or the intro gives away answer {number}.")
                if knowledge.known_share(session, language, answer) < KNOWN_WORDS_TO_ANSWER:
                    problems.append(f"Answer {number} isn't in the language being learned.")

    if not draft.source_ids:
        problems.append("Cite at least one source_id for the tip.")
    if unknown := set(draft.source_ids) - allowed_ids:
        problems.append(f"These source_ids were not given to you: {', '.join(unknown)}.")
    return problems
