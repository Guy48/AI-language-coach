"""Storing documents so they can be searched by meaning and by keyword."""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

import sqlite_vec
from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from coach.db.models import Chunk, Document
from coach.db.session import SessionFactory
from coach.rag.chunking import chunk
from coach.rag.embed import Embedder


class Collection(StrEnum):
    TECHNIQUES = "techniques"
    RESEARCH = "research"
    GRAMMAR = "grammar"


@dataclass(frozen=True)
class NewDocument:
    key: str
    title: str
    text: str
    level: str | None = None


def create_search_tables(session: Session, embedder: Embedder) -> None:
    session.execute(
        text(
            "CREATE VIRTUAL TABLE IF NOT EXISTS chunk_vectors USING vec0("
            "chunk_id INTEGER PRIMARY KEY, collection TEXT, language TEXT, "
            f"embedding FLOAT[{embedder.dimensions}] distance_metric=cosine)"
        )
    )
    # "porter" matches English endings (spacing, spaced). Accents are ignored.
    session.execute(
        text(
            "CREATE VIRTUAL TABLE IF NOT EXISTS chunk_keywords USING fts5("
            "text, tokenize='porter unicode61 remove_diacritics 2')"
        )
    )


def replace_documents(
    sessions: SessionFactory,
    embedder: Embedder,
    collection: Collection,
    language: str,
    documents: Sequence[NewDocument],
) -> None:
    """Index one collection of one language again. The language "" means all of them."""
    # Embedding is slow, so it happens before the database is locked.
    pieces = [
        (number, piece)
        for number, document in enumerate(documents)
        for piece in chunk(
            document.title, document.text, embedder.count_tokens, embedder.max_tokens
        )
    ]
    vectors = embedder.embed([piece for _, piece in pieces])

    with sessions.begin() as session:
        _delete_documents(session, collection, language)
        rows = [
            Document(collection=collection, language=language, **vars(document))
            for document in documents
        ]
        session.add_all(rows)
        session.flush()
        chunks = [Chunk(document_id=rows[number].id, text=piece) for number, piece in pieces]
        session.add_all(chunks)
        session.flush()
        for row, vector in zip(chunks, vectors, strict=True):
            session.execute(
                text("INSERT INTO chunk_vectors VALUES (:id, :collection, :language, :vector)"),
                {
                    "id": row.id,
                    "collection": collection,
                    "language": language,
                    "vector": sqlite_vec.serialize_float32(vector.tolist()),
                },
            )
            session.execute(
                text("INSERT INTO chunk_keywords (rowid, text) VALUES (:id, :text)"),
                {"id": row.id, "text": row.text},
            )


def _delete_documents(session: Session, collection: Collection, language: str) -> None:
    old = select(Document.id).where(
        Document.collection == collection, Document.language == language
    )
    for id in session.scalars(select(Chunk.id).where(Chunk.document_id.in_(old))).all():
        session.execute(text("DELETE FROM chunk_vectors WHERE chunk_id = :id"), {"id": id})
        session.execute(text("DELETE FROM chunk_keywords WHERE rowid = :id"), {"id": id})
    session.execute(delete(Chunk).where(Chunk.document_id.in_(old)))
    session.execute(delete(Document).where(Document.id.in_(old)))
