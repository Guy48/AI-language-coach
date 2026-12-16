"""Database tables."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Index, MetaData, String, UniqueConstraint
from sqlalchemy.engine import Dialect
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator


def utcnow() -> datetime:
    return datetime.now(UTC)


class UTCDateTime(TypeDecorator[datetime]):
    """SQLite drops time zones, so store UTC and put the zone back when reading."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("Datetimes must include a time zone")
        return value.astimezone(UTC).replace(tzinfo=None)

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        return None if value is None else value.replace(tzinfo=UTC)


class Base(DeclarativeBase):
    # Named constraints let later migrations change them on SQLite.
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map = {datetime: UTCDateTime, dict[str, Any]: JSON}  # noqa: RUF012


class Learner(Base):
    __tablename__ = "learners"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    target_language: Mapped[str] = mapped_column(String(8), default="es")
    cefr_level: Mapped[str | None] = mapped_column(String(2))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Lexeme(Base):
    """A dictionary word, shared by all learners."""

    __tablename__ = "lexemes"
    __table_args__ = (UniqueConstraint("language", "lemma", "pos"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    language: Mapped[str] = mapped_column(String(8), default="es")
    lemma: Mapped[str] = mapped_column(String(100))
    pos: Mapped[str] = mapped_column(String(20))
    gloss: Mapped[str] = mapped_column(default="")
    cefr_level: Mapped[str | None] = mapped_column(String(2), index=True)


class GrammarPoint(Base):
    __tablename__ = "grammar_points"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(100), unique=True)
    title: Mapped[str] = mapped_column(String(200))
    cefr_level: Mapped[str] = mapped_column(String(2))


class LearnerWord(Base):
    """One learner's memory of one word. The columns after `lexeme_id` are the FSRS card."""

    __tablename__ = "learner_words"
    __table_args__ = (Index(None, "learner_id", "due"),)

    learner_id: Mapped[int] = mapped_column(ForeignKey("learners.id"), primary_key=True)
    lexeme_id: Mapped[int] = mapped_column(ForeignKey("lexemes.id"), primary_key=True)
    state: Mapped[int]
    step: Mapped[int | None]
    stability: Mapped[float | None]
    difficulty: Mapped[float | None]
    due: Mapped[datetime]
    last_review: Mapped[datetime | None]
    reviews: Mapped[int] = mapped_column(default=0)
    lapses: Mapped[int] = mapped_column(default=0)

    lexeme: Mapped[Lexeme] = relationship()


class LearnerGrammar(Base):
    __tablename__ = "learner_grammar"

    learner_id: Mapped[int] = mapped_column(ForeignKey("learners.id"), primary_key=True)
    grammar_point_id: Mapped[int] = mapped_column(ForeignKey("grammar_points.id"), primary_key=True)
    mastery: Mapped[float]
    attempts: Mapped[int] = mapped_column(default=0)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)

    grammar_point: Mapped[GrammarPoint] = relationship()


class Exercise(Base):
    __tablename__ = "exercises"

    id: Mapped[int] = mapped_column(primary_key=True)
    learner_id: Mapped[int] = mapped_column(ForeignKey("learners.id"), index=True)
    type: Mapped[str] = mapped_column(String(50))
    content: Mapped[dict[str, Any]]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Attempt(Base):
    __tablename__ = "attempts"

    id: Mapped[int] = mapped_column(primary_key=True)
    exercise_id: Mapped[int] = mapped_column(ForeignKey("exercises.id"), index=True)
    answer: Mapped[dict[str, Any]]
    score: Mapped[float]
    feedback: Mapped[str] = mapped_column(default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    exercise: Mapped[Exercise] = relationship()
    mistakes: Mapped[list["Mistake"]] = relationship(cascade="all, delete-orphan")


class Mistake(Base):
    __tablename__ = "mistakes"

    id: Mapped[int] = mapped_column(primary_key=True)
    attempt_id: Mapped[int] = mapped_column(ForeignKey("attempts.id"), index=True)
    category: Mapped[str] = mapped_column(String(50))
    learner_text: Mapped[str]
    correction: Mapped[str]
    explanation: Mapped[str] = mapped_column(default="")
    grammar_point_id: Mapped[int | None] = mapped_column(ForeignKey("grammar_points.id"))
    lexeme_id: Mapped[int | None] = mapped_column(ForeignKey("lexemes.id"))


class AgentModel(Base):
    """Which model an agent uses, when the learner has changed the default."""

    __tablename__ = "agent_models"

    agent: Mapped[str] = mapped_column(String(20), primary_key=True)
    provider: Mapped[str] = mapped_column(String(20))
    model: Mapped[str] = mapped_column(String(200))
    effort: Mapped[str | None] = mapped_column(String(10))


class AppSettings(Base):
    """A single row of settings."""

    __tablename__ = "app_settings"

    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    local_only: Mapped[bool] = mapped_column(default=False)


class LLMCall(Base):
    """One request to a model, kept for cost and speed reporting. Holds no message text."""

    __tablename__ = "llm_calls"

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)
    agent: Mapped[str] = mapped_column(String(20))
    provider: Mapped[str] = mapped_column(String(20))
    model: Mapped[str] = mapped_column(String(200))
    # Differs from `model` when the provider switched to a fallback model.
    served_model: Mapped[str | None] = mapped_column(String(200))
    outcome: Mapped[str] = mapped_column(String(30))
    input_tokens: Mapped[int] = mapped_column(default=0)
    output_tokens: Mapped[int] = mapped_column(default=0)
    latency_ms: Mapped[int]
    # Empty when the price is unknown, which is different from free.
    cost_usd: Mapped[float | None]
