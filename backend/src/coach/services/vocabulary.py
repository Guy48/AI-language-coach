"""A learner's words and when to review them, scheduled by FSRS."""

from datetime import datetime

from fsrs import Card, Rating, Scheduler
from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import Session, joinedload

from coach.db.models import LearnerWord, Lexeme, utcnow
from coach.services.errors import NotFoundError
from coach.services.learners import get_level

SCHEDULER = Scheduler()


def review_word(
    session: Session,
    learner_id: int,
    lexeme_id: int,
    rating: Rating,
    now: datetime | None = None,
) -> LearnerWord:
    """Schedule the next review, after the learner tried to remember a word."""
    if session.get(Lexeme, lexeme_id) is None:
        raise NotFoundError(f"There is no word with ID {lexeme_id}")
    word = session.get(LearnerWord, (learner_id, lexeme_id))
    if word is None:
        word = LearnerWord(learner_id=learner_id, lexeme_id=lexeme_id, reviews=0)
        session.add(word)
    card = Card.from_dict(word.card) if word.card else Card()  # pyright: ignore[reportArgumentType]
    card, _ = SCHEDULER.review_card(card, rating, review_datetime=now or utcnow())
    word.card = dict(card.to_dict())
    word.due = card.due
    word.reviews += 1
    session.flush()
    return word


def due_words(
    session: Session, learner_id: int, language: str, limit: int | None = None
) -> list[LearnerWord]:
    """Words to review now, most overdue first."""
    return list(
        session.scalars(
            select(LearnerWord)
            .join(LearnerWord.lexeme)
            .where(*_words_of(learner_id, language), LearnerWord.due <= utcnow())
            .order_by(LearnerWord.due)
            .limit(limit)
            .options(joinedload(LearnerWord.lexeme))
        )
    )


def count_words(session: Session, learner_id: int, language: str) -> tuple[int, int]:
    """How many words the learner has started, and how many of them are due."""
    started, due = session.execute(
        select(func.count(), func.count().filter(LearnerWord.due <= utcnow()))
        .select_from(LearnerWord)
        .join(LearnerWord.lexeme)
        .where(*_words_of(learner_id, language))
    ).one()
    return started, due


def suggest_new_words(
    session: Session, learner_id: int, language: str, limit: int | None = None
) -> list[Lexeme]:
    """The most common words at the learner's level that they haven't met yet."""
    met = select(LearnerWord.lexeme_id).where(LearnerWord.learner_id == learner_id)
    return list(
        session.scalars(
            select(Lexeme)
            .where(
                Lexeme.language == language,
                Lexeme.level >= get_level(session, learner_id, language),
                # Words like "of" are better learned through grammar.
                Lexeme.pos.in_(("noun", "verb", "adjective", "adverb")),
                Lexeme.id.not_in(met),
            )
            .order_by(Lexeme.frequency_rank)
            .limit(limit)
        )
    )


def _words_of(learner_id: int, language: str) -> tuple[ColumnElement[bool], ...]:
    return LearnerWord.learner_id == learner_id, Lexeme.language == language
