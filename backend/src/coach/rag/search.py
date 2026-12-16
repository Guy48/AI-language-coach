"""Finding the documents that answer a question."""

import re
from collections import defaultdict
from collections.abc import Sequence
from enum import StrEnum

import sqlite_vec
from sqlalchemy import bindparam, select, text
from sqlalchemy.orm import Session

from coach.db.models import Document
from coach.rag.embed import Embedder
from coach.rag.index import Collection

# Pieces to fetch from each search before combining them.
CANDIDATES = 40
# The usual constant for reciprocal rank fusion.
FUSION_K = 60


class SearchMode(StrEnum):
    VECTOR = "vector"
    KEYWORD = "keyword"
    HYBRID = "hybrid"


def search(
    session: Session,
    embedder: Embedder,
    query: str,
    *,
    language: str = "",
    collections: Sequence[Collection] = tuple(Collection),
    limit: int = 5,
    mode: SearchMode = SearchMode.HYBRID,
) -> list[Document]:
    """Return whole documents, best first. Grammar notes need a `language`."""
    scope = {"collections": [str(c) for c in collections], "languages": ["", language]}
    rankings = []
    if mode != SearchMode.KEYWORD:
        rankings.append(_by_meaning(session, embedder, query, scope))
    if mode != SearchMode.VECTOR:
        rankings.append(_by_keyword(session, query, scope))

    best = _fuse(rankings)[:limit]
    documents = session.scalars(select(Document).where(Document.id.in_(best)))
    return sorted(documents, key=lambda document: best.index(document.id))


def _by_meaning(session: Session, embedder: Embedder, query: str, scope: dict) -> list[int]:
    [vector] = embedder.embed([query])
    statement = text(
        "WITH nearest AS (SELECT chunk_id, distance FROM chunk_vectors "
        "WHERE embedding MATCH :vector AND k = :k "
        "AND collection IN :collections AND language IN :languages) "
        "SELECT chunks.document_id FROM nearest JOIN chunks ON chunks.id = chunk_id "
        "ORDER BY distance"
    )
    values = {"vector": sqlite_vec.serialize_float32(vector.tolist()), "k": CANDIDATES}
    return _run(session, statement, values | scope)


def _by_keyword(session: Session, query: str, scope: dict) -> list[int]:
    # Quotes keep words like "not" from being read as search operators.
    words = [f'"{word}"' for word in re.findall(r"\w+", query)]
    if not words:
        return []
    statement = text(
        "SELECT chunks.document_id FROM chunk_keywords "
        "JOIN chunks ON chunks.id = chunk_keywords.rowid "
        "JOIN documents ON documents.id = chunks.document_id "
        "WHERE chunk_keywords MATCH :words AND documents.collection IN :collections "
        "AND documents.language IN :languages ORDER BY bm25(chunk_keywords) LIMIT :k"
    )
    return _run(session, statement, {"words": " OR ".join(words), "k": CANDIDATES} | scope)


def _run(session: Session, statement, values: dict) -> list[int]:
    """Returns document IDs, each once, at the position of its best piece."""
    lists = [bindparam(name, expanding=True) for name in ("collections", "languages")]
    return list(dict.fromkeys(session.scalars(statement.bindparams(*lists), values)))


def _fuse(rankings: list[list[int]]) -> list[int]:
    """Reciprocal rank fusion. It uses positions, because the two scores aren't comparable."""
    scores: defaultdict[int, float] = defaultdict(float)
    for ranking in rankings:
        for position, document_id in enumerate(ranking, start=1):
            scores[document_id] += 1 / (FUSION_K + position)
    return sorted(scores, key=lambda id: scores[id], reverse=True)
