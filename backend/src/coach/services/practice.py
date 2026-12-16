"""Saving exercises and their results, and reading them back."""

from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

from fsrs import Rating
from sqlalchemy import select
from sqlalchemy.orm import Session

from coach.db.models import Exercise, LearnerGrammar, utcnow
from coach.services import vocabulary
from coach.services.errors import NotFoundError

# How far mastery moves towards each new score.
MASTERY_STEP = 0.3
STARTING_MASTERY = 0.5
# Two answers are too few to call something a weakness.
MIN_ATTEMPTS = 3
WEAK_BELOW = 0.6


def save_exercise(
    session: Session,
    learner_id: int,
    language: str,
    type: str,
    content: dict[str, Any],
    steps: Sequence[dict[str, Any]] = (),
) -> Exercise:
    exercise = Exercise(
        learner_id=learner_id, language=language, type=type, content=content, steps=list(steps)
    )
    session.add(exercise)
    session.flush()
    return exercise


def get_exercise(session: Session, learner_id: int, exercise_id: int) -> Exercise:
    exercise = session.get(Exercise, exercise_id)
    if exercise is None or exercise.learner_id != learner_id:
        raise NotFoundError(f"There is no exercise with ID {exercise_id}")
    return exercise


def record_result(
    session: Session,
    learner_id: int,
    exercise_id: int,
    score: float,
    mistakes: Sequence[dict[str, Any]] = (),
    word_ratings: Mapping[int, Rating] | None = None,
    now: datetime | None = None,
) -> None:
    """Save a score, and update the words and the grammar it says something about."""
    exercise = get_exercise(session, learner_id, exercise_id)
    exercise.score = score
    exercise.mistakes = list(mistakes)
    exercise.answered_at = now or utcnow()
    for lexeme_id, rating in (word_ratings or {}).items():
        vocabulary.review_word(session, learner_id, lexeme_id, rating, now)
    if key := exercise.content.get("grammar_key"):
        _update_mastery(session, learner_id, exercise.language, key, score)
    session.flush()


def _update_mastery(
    session: Session, learner_id: int, language: str, key: str, score: float
) -> None:
    row = session.get(LearnerGrammar, (learner_id, language, key))
    if row is None:
        row = LearnerGrammar(
            learner_id=learner_id,
            language=language,
            key=key,
            mastery=STARTING_MASTERY,
            attempts=0,
        )
        session.add(row)
    row.mastery += MASTERY_STEP * (score - row.mastery)
    row.attempts += 1


def history(
    session: Session, learner_id: int, language: str, limit: int | None = None
) -> list[Exercise]:
    """The latest answered exercises, newest first."""
    return list(
        session.scalars(
            select(Exercise)
            .where(
                Exercise.learner_id == learner_id,
                Exercise.language == language,
                Exercise.score.is_not(None),
            )
            .order_by(Exercise.answered_at.desc())
            .limit(limit)
        )
    )


def practised_grammar(session: Session, learner_id: int, language: str) -> list[LearnerGrammar]:
    """Every grammar topic the learner has tried, weakest first."""
    return list(
        session.scalars(
            select(LearnerGrammar)
            .where(LearnerGrammar.learner_id == learner_id, LearnerGrammar.language == language)
            .order_by(LearnerGrammar.mastery)
        )
    )


def weak_grammar(session: Session, learner_id: int, language: str) -> list[LearnerGrammar]:
    """Grammar the learner keeps getting wrong, weakest first."""
    return [
        row
        for row in practised_grammar(session, learner_id, language)
        if row.attempts >= MIN_ATTEMPTS and row.mastery < WEAK_BELOW
    ]
