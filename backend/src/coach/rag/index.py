"""Storing documents so they can be searched by meaning and by keyword."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum

import numpy as np
import sqlite_vec
from sqlalchemy import delete, insert, select, text
from sqlalchemy.orm import Session

from coach.db.models import AppSettings, Chunk, Document
from coach.rag.chunking import chunk
from coach.rag.embed import Embedder


class Collection(StrEnum):
    TECHNIQUES = "techniques"
    RESEARCH = "research"
    GRAMMAR = "grammar"
    VOCABULARY = "vocabulary"


# What a general question searches. Thousands of tiny word entries would crowd out the real
# answers: leaving them in halves the share of questions answered. See evals/reports.
KNOWLEDGE = (Collection.TECHNIQUES, Collection.RESEARCH, Collection.GRAMMAR)


@dataclass(frozen=True)
class NewDocument:
    key: str
    title: str
    text: str
    cefr_level: str | None = None


@dataclass(frozen=True)
class PreparedDocument:
    document: NewDocument
    pieces: list[str] = field(repr=False)
    vectors: list[np.ndarray] = field(repr=False)


def prepare(embedder: Embedder, documents: Sequence[NewDocument]) -> list[PreparedDocument]:
    """The slow part. It needs no database, so nothing is locked while it runs."""
    pieces = [
        chunk(doc.title, doc.text, embedder.count_tokens, embedder.max_tokens) for doc in documents
    ]
    vectors = iter(embedder.embed([piece for group in pieces for piece in group]))
    return [
        PreparedDocument(doc, group, [next(vectors) for _ in group])
        for doc, group in zip(documents, pieces, strict=True)
    ]


def replace_documents(
    session: Session,
    embedder: Embedder,
    collection: Collection,
    language: str,
    documents: Sequence[PreparedDocument],
) -> None:
    """Swap in a new version of one collection for one language ("" means every language)."""
    _create_search_tables(session, embedder)
    old = select(Document.id).where(
        Document.collection == collection, Document.language == language
    )
    old_chunks = session.scalars(select(Chunk.id).where(Chunk.document_id.in_(old))).all()
    for table, key in (("chunk_vectors", "chunk_id"), ("chunk_keywords", "rowid")):
        if old_chunks:
            session.execute(
                text(f"DELETE FROM {table} WHERE {key} = :id"), [{"id": id} for id in old_chunks]
            )
    session.execute(delete(Chunk).where(Chunk.document_id.in_(old)))
    session.execute(
        delete(Document).where(Document.collection == collection, Document.language == language)
    )

    rows = [
        Document(
            collection=collection,
            language=language,
            key=item.document.key,
            title=item.document.title,
            text=item.document.text,
            cefr_level=item.document.cefr_level,
        )
        for item in documents
    ]
    session.add_all(rows)
    session.flush()
    pairs = [
        (row.id, piece, vector)
        for row, item in zip(rows, documents, strict=True)
        for piece, vector in zip(item.pieces, item.vectors, strict=True)
    ]
    if not pairs:
        return
    ids = session.scalars(
        insert(Chunk).returning(Chunk.id, sort_by_parameter_order=True),
        [{"document_id": document_id, "text": piece} for document_id, piece, _ in pairs],
    ).all()
    session.execute(
        text(
            "INSERT INTO chunk_vectors (chunk_id, collection, language, embedding) "
            "VALUES (:id, :collection, :language, :embedding)"
        ),
        [
            {
                "id": id,
                "collection": collection.value,
                "language": language,
                "embedding": sqlite_vec.serialize_float32(vector.tolist()),
            }
            for id, (_, _, vector) in zip(ids, pairs, strict=True)
        ],
    )
    session.execute(
        text("INSERT INTO chunk_keywords (rowid, text) VALUES (:id, :text)"),
        [{"id": id, "text": piece} for id, (_, piece, _) in zip(ids, pairs, strict=True)],
    )


def _create_search_tables(session: Session, embedder: Embedder) -> None:
    settings = session.get(AppSettings, 1)
    if settings is None:
        settings = AppSettings(id=1)
        session.add(settings)
    if settings.embedding_model not in (None, embedder.name):
        raise RuntimeError(
            f"The knowledge base was built with {settings.embedding_model}. "
            f"Reinstall the languages to switch to {embedder.name}."
        )
    settings.embedding_model = embedder.name
    session.flush()
    session.execute(
        text(
            "CREATE VIRTUAL TABLE IF NOT EXISTS chunk_vectors USING vec0("
            "chunk_id INTEGER PRIMARY KEY, collection TEXT, language TEXT, "
            f"embedding FLOAT[{embedder.dimensions}] distance_metric=cosine)"
        )
    )
    # "porter" matches word endings in English (spacing, spaced). Removing accents lets
    # learners search without typing them.
    session.execute(
        text(
            "CREATE VIRTUAL TABLE IF NOT EXISTS chunk_keywords USING fts5("
            "text, content='', contentless_delete=1, "
            "tokenize='porter unicode61 remove_diacritics 2')"
        )
    )
