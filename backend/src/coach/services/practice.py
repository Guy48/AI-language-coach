"""Saving exercises and recording what the learner got right and wrong."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from fsrs import Rating
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from coach.db.models import (
    AgentStep,
    Attempt,
    Exercise,
    GrammarPoint,
    LearnerGrammar,
    Mistake,
    utcnow,
)
from coach.services import vocabulary
from coach.services.errors import NotFoundError

# Mastery moves this far towards each new score, so recent answers count most.
MASTERY_STEP = 0.3
STARTING_MASTERY = 0.5


@dataclass(frozen=True)
class NewMistake:
    category: str
    learner_text: str
    correction: str
    explanation: str = ""
    grammar_point_id: int | None = None
    lexeme_id: int | None = None


def save_exercise(
    session: Session, learner_id: int, language: str, type: str, content: dict[str, Any]
) -> Exercise:
    exercise = Exercise(learner_id=learner_id, language=language, type=type, content=content)
    session.add(exercise)
    session.flush()
    return exercise


def get_exercise(session: Session, learner_id: int, exercise_id: int) -> Exercise:
    """Someone else's exercise counts as missing."""
    exercise = session.get(Exercise, exercise_id)
    if exercise is None or exercise.learner_id != learner_id:
        raise NotFoundError(f"There is no exercise with ID {exercise_id}")
    return exercise


def list_attempts(session: Session, exercise_id: int) -> list[Attempt]:
    """The answers given so far, oldest first."""
    return list(
        session.scalars(
            select(Attempt)
            .where(Attempt.exercise_id == exercise_id)
            .order_by(Attempt.id)
            .options(selectinload(Attempt.mistakes))
        )
    )


def list_steps(session: Session, exercise_id: int) -> list[AgentStep]:
    """How an exercise was made and graded, in order."""
    return list(
        session.scalars(
            select(AgentStep).where(AgentStep.exercise_id == exercise_id).order_by(AgentStep.id)
        )
    )


def record_attempt(
    session: Session,
    learner_id: int,
    exercise_id: int,
    *,
    answer: dict[str, Any],
    score: float,
    feedback: str = "",
    mistakes: Sequence[NewMistake] = (),
    word_ratings: Mapping[int, Rating] | None = None,
    grammar_scores: Mapping[int, float] | None = None,
    now: datetime | None = None,
) -> Attempt:
    """Store an answer, then update the word schedule and grammar mastery it affects."""
    now = now or utcnow()
    for value in (score, *(grammar_scores or {}).values()):
        if not 0 <= value <= 1:
            raise ValueError(f"Scores must be between 0 and 1, got {value}")
    get_exercise(session, learner_id, exercise_id)

    attempt = Attempt(
        exercise_id=exercise_id,
        answer=answer,
        score=score,
        feedback=feedback,
        created_at=now,
        mistakes=[Mistake(**vars(mistake)) for mistake in mistakes],
    )
    session.add(attempt)
    for lexeme_id, rating in (word_ratings or {}).items():
        vocabulary.review_word(session, learner_id, lexeme_id, rating, now)
    for grammar_point_id, grammar_score in (grammar_scores or {}).items():
        update_mastery(session, learner_id, grammar_point_id, grammar_score)
    session.flush()
    return attempt


def update_mastery(session: Session, learner_id: int, grammar_point_id: int, score: float) -> None:
    row = session.get(LearnerGrammar, (learner_id, grammar_point_id))
    if row is None:
        if session.get(GrammarPoint, grammar_point_id) is None:
            raise NotFoundError(f"There is no grammar point with ID {grammar_point_id}")
        row = LearnerGrammar(
            learner_id=learner_id,
            grammar_point_id=grammar_point_id,
            mastery=STARTING_MASTERY,
            attempts=0,
        )
        session.add(row)
    row.mastery += MASTERY_STEP * (score - row.mastery)
    row.attempts += 1
