"""Database tables."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.engine import Dialect
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator


def utcnow() -> datetime:
    return datetime.now(UTC)


class UTCDateTime(TypeDecorator[datetime]):
    """SQLite drops time zones, so this stores UTC and puts the zone back when reading."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        return value and value.astimezone(UTC).replace(tzinfo=None)

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        return value and value.replace(tzinfo=UTC)


class Base(DeclarativeBase):
    type_annotation_map = {  # noqa: RUF012
        datetime: UTCDateTime,
        dict[str, Any]: JSON,
        list[dict[str, Any]]: JSON,
    }


# --- The learner -------------------------------------------------------------------------


class Learner(Base):
    __tablename__ = "learners"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]

    languages: Mapped[list["LearnerLanguage"]] = relationship(order_by="LearnerLanguage.language")


class LearnerLanguage(Base):
    __tablename__ = "learner_languages"

    learner_id: Mapped[int] = mapped_column(ForeignKey("learners.id"), primary_key=True)
    language: Mapped[str] = mapped_column(primary_key=True)
    level: Mapped[str]


class LearnerWord(Base):
    """One learner's memory of one word."""

    __tablename__ = "learner_words"

    learner_id: Mapped[int] = mapped_column(ForeignKey("learners.id"), primary_key=True)
    lexeme_id: Mapped[int] = mapped_column(ForeignKey("lexemes.id"), primary_key=True)
    # The state of the spaced repetition algorithm (FSRS).
    card: Mapped[dict[str, Any]]
    due: Mapped[datetime]
    reviews: Mapped[int]

    lexeme: Mapped["Lexeme"] = relationship()


class LearnerGrammar(Base):
    """How well a learner knows one grammar topic, from 0 to 1."""

    __tablename__ = "learner_grammar"

    learner_id: Mapped[int] = mapped_column(ForeignKey("learners.id"), primary_key=True)
    language: Mapped[str] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(primary_key=True)
    mastery: Mapped[float]
    attempts: Mapped[int]


class Exercise(Base):
    __tablename__ = "exercises"

    id: Mapped[int] = mapped_column(primary_key=True)
    learner_id: Mapped[int] = mapped_column(ForeignKey("learners.id"), index=True)
    language: Mapped[str]
    type: Mapped[str]
    content: Mapped[dict[str, Any]]
    # What the agents did, for "How this was made".
    steps: Mapped[list[dict[str, Any]]]
    # Filled in once it has been answered.
    score: Mapped[float | None]
    mistakes: Mapped[list[dict[str, Any]]] = mapped_column(default=list)
    answered_at: Mapped[datetime | None]


# --- Words and sentences -------------------------------------------------------------------


class Lexeme(Base):
    """A dictionary word."""

    __tablename__ = "lexemes"

    id: Mapped[int] = mapped_column(primary_key=True)
    language: Mapped[str] = mapped_column(index=True)
    lemma: Mapped[str]
    pos: Mapped[str]
    gloss: Mapped[str]
    # 1 is the most common word. The level is estimated from it.
    frequency_rank: Mapped[int]
    level: Mapped[str]


class WordForm(Base):
    """Every spelling of a word, such as "fui" for "ir", in lower case."""

    __tablename__ = "word_forms"

    lexeme_id: Mapped[int] = mapped_column(ForeignKey("lexemes.id"), primary_key=True)
    form: Mapped[str] = mapped_column(primary_key=True, index=True)


class Sentence(Base):
    """A real example sentence with its English translation."""

    __tablename__ = "sentences"

    id: Mapped[int] = mapped_column(primary_key=True)
    text: Mapped[str]
    translation: Mapped[str]
    tatoeba_id: Mapped[int]


class SentenceWord(Base):
    __tablename__ = "sentence_words"

    lexeme_id: Mapped[int] = mapped_column(ForeignKey("lexemes.id"), primary_key=True)
    sentence_id: Mapped[int] = mapped_column(ForeignKey("sentences.id"), primary_key=True)


# --- Knowledge base -------------------------------------------------------------------------


class Source(Base):
    """A research paper."""

    __tablename__ = "sources"

    id: Mapped[str] = mapped_column(primary_key=True)
    authors: Mapped[str]
    year: Mapped[int]
    title: Mapped[str]
    journal: Mapped[str]
    url: Mapped[str]


class Technique(Base):
    """A learning technique that exercises are built on."""

    __tablename__ = "techniques"

    key: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    what: Mapped[str]
    why: Mapped[str]

    sources: Mapped[list[Source]] = relationship(secondary="technique_sources")


class TechniqueSource(Base):
    __tablename__ = "technique_sources"

    technique_key: Mapped[str] = mapped_column(ForeignKey("techniques.key"), primary_key=True)
    source_id: Mapped[str] = mapped_column(ForeignKey("sources.id"), primary_key=True)


class Document(Base):
    """What a search returns: a technique, a paper or a grammar note."""

    __tablename__ = "documents"
    __table_args__ = (UniqueConstraint("collection", "language", "key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    collection: Mapped[str]
    # Empty for knowledge that applies to every language.
    language: Mapped[str]
    key: Mapped[str]
    title: Mapped[str]
    text: Mapped[str]
    level: Mapped[str | None]


class Chunk(Base):
    """A piece of a document, small enough for the embedding model to read in full."""

    __tablename__ = "chunks"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"), index=True)
    text: Mapped[str]
