"""Reading back a learner's history and weak spots."""

from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload, selectinload

from coach.db.models import Attempt, Exercise, GrammarPoint, LearnerGrammar
from coach.services import vocabulary

# Two answers are too few to call something a weakness.
MIN_ATTEMPTS = 3
WEAK_BELOW = 0.6
# Enough due words to fill a review.
ENOUGH_DUE = 5


def history(session: Session, learner_id: int, language: str, limit: int = 20) -> list[Attempt]:
    """The latest answers with their exercises and mistakes, newest first."""
    return list(
        session.scalars(
            select(Attempt)
            .join(Attempt.exercise)
            .where(Exercise.learner_id == learner_id, Exercise.language == language)
            .order_by(Attempt.created_at.desc(), Attempt.id.desc())
            .limit(limit)
            .options(joinedload(Attempt.exercise), selectinload(Attempt.mistakes))
        )
    )


def weak_grammar(
    session: Session, learner_id: int, language: str, limit: int = 5
) -> list[LearnerGrammar]:
    """Grammar the learner keeps getting wrong, weakest first."""
    return list(
        session.scalars(
            select(LearnerGrammar)
            .join(LearnerGrammar.grammar_point)
            .where(
                LearnerGrammar.learner_id == learner_id,
                GrammarPoint.language == language,
                LearnerGrammar.attempts >= MIN_ATTEMPTS,
                LearnerGrammar.mastery < WEAK_BELOW,
            )
            .order_by(LearnerGrammar.mastery)
            .limit(limit)
            .options(joinedload(LearnerGrammar.grammar_point))
        )
    )


def practised_grammar(session: Session, learner_id: int, language: str) -> list[LearnerGrammar]:
    """Every grammar topic the learner has tried, weakest first."""
    return list(
        session.scalars(
            select(LearnerGrammar)
            .join(LearnerGrammar.grammar_point)
            .where(LearnerGrammar.learner_id == learner_id, GrammarPoint.language == language)
            .order_by(LearnerGrammar.mastery)
            .options(joinedload(LearnerGrammar.grammar_point))
        )
    )


def daily_activity(
    session: Session, learner_id: int, language: str, today: date, days: int = 14
) -> dict[date, int]:
    """How many exercises were answered on each of the last days, oldest first."""
    counts = {today - timedelta(days=back): 0 for back in reversed(range(days))}
    answered = session.scalars(
        select(Attempt.created_at)
        .join(Attempt.exercise)
        .where(Exercise.learner_id == learner_id, Exercise.language == language)
        # A day of margin, because the database keeps UTC and the learner has their own day.
        .where(Attempt.created_at >= datetime.now(UTC) - timedelta(days=days + 1))
    )
    for moment in answered:
        day = moment.astimezone().date()
        if day in counts:
            counts[day] += 1
    return counts


def recommend(
    session: Session, learner_id: int, language: str, exercise_keys: Sequence[str]
) -> tuple[str, str]:
    """The exercise to suggest, and why."""
    due = vocabulary.count_due(session, learner_id, language)
    if due >= ENOUGH_DUE:
        return "word_review", f"{due} words are ready to review."
    if weak := weak_grammar(session, learner_id, language, limit=1):
        return "grammar_practice", f"“{weak[0].grammar_point.title}” keeps causing mistakes."
    last_done = {
        kind: when
        for kind, when in session.execute(
            select(Exercise.type, func.max(Attempt.created_at))
            .join(Attempt, Attempt.exercise_id == Exercise.id)
            .where(Exercise.learner_id == learner_id, Exercise.language == language)
            .group_by(Exercise.type)
        )
    }
    for key in exercise_keys:
        if key not in last_done:
            return key, "You haven't tried this one yet."
    oldest = min(exercise_keys, key=lambda key: last_done[key])
    return oldest, "It's been a while since you did this one."
