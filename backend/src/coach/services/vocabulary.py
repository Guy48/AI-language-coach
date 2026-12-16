"""A learner's words and when to review them, scheduled by FSRS."""

from collections.abc import Iterable
from datetime import datetime, timedelta

from fsrs import Card, Rating, Scheduler, State
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from coach.db.models import LearnerLanguage, LearnerWord, Lexeme, utcnow
from coach.services.errors import NotFoundError

SCHEDULER = Scheduler()

# A word the learner already knew skips the learning steps. It comes back once after about
# a month, so a wrong guess in the assessment gets corrected.
KNOWN_STABILITY_DAYS = 30.0
KNOWN_DIFFICULTY = 5.0


def _to_card(word: LearnerWord) -> Card:
    return Card(
        card_id=word.lexeme_id,
        state=State(word.state),
        step=word.step,
        stability=word.stability,
        difficulty=word.difficulty,
        due=word.due,
        last_review=word.last_review,
    )


def _apply_card(word: LearnerWord, card: Card) -> None:
    word.state = card.state.value
    word.step = card.step
    word.stability = card.stability
    word.difficulty = card.difficulty
    word.due = card.due
    word.last_review = card.last_review


def _get_or_add(session: Session, learner_id: int, lexeme_id: int, now: datetime) -> LearnerWord:
    word = session.get(LearnerWord, (learner_id, lexeme_id))
    if word is None:
        if session.get(Lexeme, lexeme_id) is None:
            raise NotFoundError(f"There is no word with ID {lexeme_id}")
        word = LearnerWord(learner_id=learner_id, lexeme_id=lexeme_id, reviews=0, lapses=0)
        _apply_card(word, Card(card_id=lexeme_id, due=now))
        session.add(word)
    return word


def start_learning(
    session: Session, learner_id: int, lexeme_ids: Iterable[int], now: datetime | None = None
) -> list[LearnerWord]:
    """Add words to the learner's queue, due right away. Words already there are unchanged."""
    now = now or utcnow()
    words = [_get_or_add(session, learner_id, lexeme_id, now) for lexeme_id in lexeme_ids]
    session.flush()
    return words


def mark_known(
    session: Session, learner_id: int, lexeme_ids: Iterable[int], now: datetime | None = None
) -> None:
    """Record words the learner already knew. Words with review history are unchanged."""
    now = now or utcnow()
    for lexeme_id in lexeme_ids:
        word = _get_or_add(session, learner_id, lexeme_id, now)
        if word.reviews:
            continue
        _apply_card(
            word,
            Card(
                card_id=lexeme_id,
                state=State.Review,
                stability=KNOWN_STABILITY_DAYS,
                difficulty=KNOWN_DIFFICULTY,
                due=now + timedelta(days=KNOWN_STABILITY_DAYS),
                last_review=now,
            ),
        )
    session.flush()


def review_word(
    session: Session,
    learner_id: int,
    lexeme_id: int,
    rating: Rating,
    now: datetime | None = None,
    scheduler: Scheduler = SCHEDULER,
) -> LearnerWord:
    """Update the schedule after the learner tried to recall a word."""
    now = now or utcnow()
    word = _get_or_add(session, learner_id, lexeme_id, now)
    if rating is Rating.Again and word.state == State.Review.value:
        word.lapses += 1
    card, _log = scheduler.review_card(_to_card(word), rating, review_datetime=now)
    _apply_card(word, card)
    word.reviews += 1
    session.flush()
    return word


def due_words(
    session: Session, learner_id: int, language: str, limit: int = 20, now: datetime | None = None
) -> list[LearnerWord]:
    """Words to review now, most overdue first."""
    return list(
        session.scalars(
            select(LearnerWord)
            .join(LearnerWord.lexeme)
            .where(
                LearnerWord.learner_id == learner_id,
                Lexeme.language == language,
                LearnerWord.due <= (now or utcnow()),
            )
            .order_by(LearnerWord.due, LearnerWord.lexeme_id)
            .limit(limit)
            .options(joinedload(LearnerWord.lexeme))
        )
    )


def count_due(session: Session, learner_id: int, language: str, now: datetime | None = None) -> int:
    return (
        session.scalar(
            select(func.count())
            .select_from(LearnerWord)
            .join(LearnerWord.lexeme)
            .where(
                LearnerWord.learner_id == learner_id,
                Lexeme.language == language,
                LearnerWord.due <= (now or utcnow()),
            )
        )
        or 0
    )


def suggest_new_words(
    session: Session, learner_id: int, language: str, limit: int = 10
) -> list[Lexeme]:
    """The most common words at the learner's level or above that they haven't met yet."""
    learning = session.get(LearnerLanguage, (learner_id, language))
    level = learning.cefr_level if learning else None
    met = select(LearnerWord.lexeme_id).where(LearnerWord.learner_id == learner_id)
    return list(
        session.scalars(
            select(Lexeme)
            .where(
                Lexeme.language == language,
                Lexeme.frequency_rank.is_not(None),
                Lexeme.cefr_level >= (level or "A1"),
                # Words like "of" are better learned through grammar than one at a time.
                Lexeme.pos.in_(("noun", "verb", "adjective", "adverb")),
                Lexeme.id.not_in(met),
            )
            .order_by(Lexeme.frequency_rank)
            .limit(limit)
        )
    )


def count_words(session: Session, learner_id: int, language: str) -> dict[str, int]:
    """How many words are still being learned, and how many have reached long-term review."""
    rows = session.execute(
        select(LearnerWord.state, func.count())
        .join(LearnerWord.lexeme)
        .where(LearnerWord.learner_id == learner_id, Lexeme.language == language)
        .group_by(LearnerWord.state)
    )
    by_state = {state: count for state, count in rows}
    known = by_state.get(State.Review.value, 0)
    return {"learning": sum(by_state.values()) - known, "known": known}
