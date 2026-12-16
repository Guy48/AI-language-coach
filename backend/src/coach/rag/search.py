"""Finding the passages that answer a question."""

import re
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

import sqlite_vec
from sqlalchemy import bindparam, select, text
from sqlalchemy.orm import Session

from coach.db.models import AppSettings, Chunk, Document
from coach.rag.embed import Embedder
from coach.rag.index import KNOWLEDGE, Collection
from coach.services.errors import NotReadyError

# Pieces to fetch from each search before merging. Several can belong to one document.
CANDIDATES = 40
# The usual constant for reciprocal rank fusion. It stops one first place from deciding alone.
FUSION_K = 60


class SearchMode(StrEnum):
    VECTOR = "vector"
    KEYWORD = "keyword"
    HYBRID = "hybrid"


@dataclass(frozen=True)
class Passage:
    document: Document
    # The piece that matched best. The document has the full text around it.
    matched_text: str
    score: float


def search(
    session: Session,
    embedder: Embedder,
    query: str,
    *,
    languages: Sequence[str] = (),
    collections: Sequence[Collection] = KNOWLEDGE,
    limit: int = 5,
    mode: SearchMode = SearchMode.HYBRID,
) -> list[Passage]:
    """Return whole documents, best first.

    Knowledge that applies to every language is always included. Other knowledge only counts
    when its language is listed. Words are only searched when asked for by collection.
    """
    settings = session.get(AppSettings, 1)
    if settings is None or settings.embedding_model is None:
        raise NotReadyError("There is nothing to search yet. Choose a language to set it up.")
    if settings.embedding_model != embedder.name:
        raise NotReadyError("The search model has changed. Reinstall your languages to use it.")

    scope = {"collections": [c.value for c in collections], "languages": ["", *languages]}
    rankings = []
    if mode in (SearchMode.VECTOR, SearchMode.HYBRID):
        rankings.append(_by_meaning(session, embedder, query, scope))
    if mode in (SearchMode.KEYWORD, SearchMode.HYBRID):
        rankings.append(_by_keyword(session, query, scope))
    return _merge(session, rankings, limit)


def _by_meaning(session: Session, embedder: Embedder, query: str, scope: dict) -> list[int]:
    [vector] = embedder.embed([query])
    statement = text(
        "SELECT chunk_id FROM chunk_vectors WHERE embedding MATCH :vector AND k = :k "
        "AND collection IN :collections AND language IN :languages ORDER BY distance"
    ).bindparams(bindparam("collections", expanding=True), bindparam("languages", expanding=True))
    values = {"vector": sqlite_vec.serialize_float32(vector.tolist()), "k": CANDIDATES}
    return list(session.scalars(statement, values | scope))


def _by_keyword(session: Session, query: str, scope: dict) -> list[int]:
    # Quoting each word keeps punctuation and words like "not" from being read as operators.
    words = [f'"{word}"' for word in re.findall(r"\w+", query)]
    if not words:
        return []
    statement = text(
        "SELECT chunks.id FROM chunk_keywords "
        "JOIN chunks ON chunks.id = chunk_keywords.rowid "
        "JOIN documents ON documents.id = chunks.document_id "
        "WHERE chunk_keywords MATCH :words AND documents.collection IN :collections "
        "AND documents.language IN :languages ORDER BY bm25(chunk_keywords) LIMIT :k"
    ).bindparams(bindparam("collections", expanding=True), bindparam("languages", expanding=True))
    return list(session.scalars(statement, {"words": " OR ".join(words), "k": CANDIDATES} | scope))


def _merge(session: Session, rankings: list[list[int]], limit: int) -> list[Passage]:
    """Combine rankings by position, because their scores aren't comparable."""
    found = {id for ranking in rankings for id in ranking}
    chunks = {row.id: row for row in session.scalars(select(Chunk).where(Chunk.id.in_(found)))}

    scores: defaultdict[int, float] = defaultdict(float)
    best_piece: dict[int, tuple[float, str]] = {}
    for ranking in rankings:
        # A long document gets one vote per search, however many of its pieces matched.
        documents = list(dict.fromkeys(chunks[id].document_id for id in ranking))
        for position, document_id in enumerate(documents, start=1):
            scores[document_id] += 1 / (FUSION_K + position)
        for position, id in enumerate(ranking, start=1):
            piece = chunks[id]
            candidate = (1 / (FUSION_K + position), piece.text)
            best_piece[piece.document_id] = max(
                best_piece.get(piece.document_id, candidate), candidate
            )

    best = sorted(scores, key=lambda id: (-scores[id], id))[:limit]
    documents = {
        row.id: row for row in session.scalars(select(Document).where(Document.id.in_(best)))
    }
    return [Passage(documents[id], best_piece[id][1], scores[id]) for id in best]
