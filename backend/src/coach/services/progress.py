"""Reading back a learner's history and weak spots."""

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from coach.db.models import Attempt, Exercise, GrammarPoint, LearnerGrammar

# Two answers are too few to call something a weakness.
MIN_ATTEMPTS = 3
WEAK_BELOW = 0.6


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
