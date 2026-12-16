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
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    languages: Mapped[list["LearnerLanguage"]] = relationship(
        cascade="all, delete-orphan", order_by="LearnerLanguage.started_at"
    )


class LearnerLanguage(Base):
    """A language someone is learning. One learner can have several."""

    __tablename__ = "learner_languages"

    learner_id: Mapped[int] = mapped_column(ForeignKey("learners.id"), primary_key=True)
    language: Mapped[str] = mapped_column(String(8), primary_key=True)
    cefr_level: Mapped[str | None] = mapped_column(String(2))
    started_at: Mapped[datetime] = mapped_column(default=utcnow)


class InstalledLanguage(Base):
    """A language whose materials have been downloaded to this machine."""

    __tablename__ = "installed_languages"

    language: Mapped[str] = mapped_column(String(8), primary_key=True)
    installed_at: Mapped[datetime] = mapped_column(default=utcnow)


class Lexeme(Base):
    """A dictionary word, shared by all learners."""

    __tablename__ = "lexemes"
    __table_args__ = (UniqueConstraint("language", "lemma", "pos"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    language: Mapped[str] = mapped_column(String(8))
    lemma: Mapped[str] = mapped_column(String(100))
    pos: Mapped[str] = mapped_column(String(20))
    gloss: Mapped[str] = mapped_column(default="")
    # 1 is the most common word. Empty for words that a newer word list dropped.
    frequency_rank: Mapped[int | None]
    # Estimated from the rank, not assigned by a teacher.
    cefr_level: Mapped[str | None] = mapped_column(String(2), index=True)


class WordForm(Base):
    """Every spelling of a word, such as "fui" for "ir", in lower case."""

    __tablename__ = "word_forms"

    lexeme_id: Mapped[int] = mapped_column(ForeignKey("lexemes.id"), primary_key=True)
    form: Mapped[str] = mapped_column(String(100), primary_key=True, index=True)


class Sentence(Base):
    """A real example sentence with its English translation."""

    __tablename__ = "sentences"
    __table_args__ = (UniqueConstraint("language", "tatoeba_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    language: Mapped[str] = mapped_column(String(8))
    text: Mapped[str]
    translation: Mapped[str]
    # Needed for attribution: https://tatoeba.org/sentences/show/<id>
    tatoeba_id: Mapped[int]


class SentenceWord(Base):
    __tablename__ = "sentence_words"

    lexeme_id: Mapped[int] = mapped_column(ForeignKey("lexemes.id"), primary_key=True)
    sentence_id: Mapped[int] = mapped_column(
        ForeignKey("sentences.id"), primary_key=True, index=True
    )


class GrammarPoint(Base):
    __tablename__ = "grammar_points"
    __table_args__ = (UniqueConstraint("language", "key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    language: Mapped[str] = mapped_column(String(8))
    key: Mapped[str] = mapped_column(String(100))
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
    language: Mapped[str] = mapped_column(String(8))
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


class AgentStep(Base):
    """One thing an agent or the app did for an exercise, for the "How this was made" panel."""

    __tablename__ = "agent_steps"

    id: Mapped[int] = mapped_column(primary_key=True)
    exercise_id: Mapped[int] = mapped_column(ForeignKey("exercises.id"), index=True)
    agent: Mapped[str] = mapped_column(String(20))
    action: Mapped[str] = mapped_column(String(20))
    summary: Mapped[str]
    detail: Mapped[dict[str, Any]]
    duration_ms: Mapped[int]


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
    # The model that made the stored vectors. Vectors from two models can't be compared.
    embedding_model: Mapped[str | None] = mapped_column(String(200))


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


# --- Knowledge base ---------------------------------------------------------------------


class Source(Base):
    """A research paper behind a learning technique."""

    __tablename__ = "sources"

    id: Mapped[str] = mapped_column(String(60), primary_key=True)
    authors: Mapped[str]
    year: Mapped[int]
    title: Mapped[str]
    journal: Mapped[str]
    url: Mapped[str]
    note: Mapped[str] = mapped_column(default="")
    abstract: Mapped[str | None]


class Technique(Base):
    """One of the ten learning techniques."""

    __tablename__ = "techniques"

    number: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(60), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    what: Mapped[str]
    why: Mapped[str]

    sources: Mapped[list[Source]] = relationship(secondary="technique_sources")


class TechniqueSource(Base):
    __tablename__ = "technique_sources"

    technique_number: Mapped[int] = mapped_column(ForeignKey("techniques.number"), primary_key=True)
    source_id: Mapped[str] = mapped_column(ForeignKey("sources.id"), primary_key=True)


class Document(Base):
    """Something worth retrieving as a whole: a technique, paper, grammar note or word."""

    __tablename__ = "documents"
    __table_args__ = (UniqueConstraint("collection", "language", "key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    collection: Mapped[str] = mapped_column(String(20))
    # Empty for knowledge that applies to every language.
    language: Mapped[str] = mapped_column(String(8), default="")
    key: Mapped[str] = mapped_column(String(150))
    title: Mapped[str]
    text: Mapped[str]
    cefr_level: Mapped[str | None] = mapped_column(String(2))


class Chunk(Base):
    """A piece of a document that is small enough for the embedding model to read in full.

    Its vector and search index entry share this ID. They live in the virtual tables made by
    `coach.rag.index`, which can be rebuilt from the documents at any time.
    """

    __tablename__ = "chunks"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"), index=True)
    text: Mapped[str]

    document: Mapped[Document] = relationship()
