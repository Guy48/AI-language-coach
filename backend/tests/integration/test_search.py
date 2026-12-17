"""Indexing documents, and finding them by meaning and by keyword."""

import pytest
from sqlalchemy import func, select, text

from coach.context import AppContext
from coach.db.models import Chunk
from coach.rag.index import Collection, NewDocument, replace_documents
from coach.rag.search import SearchMode, search


@pytest.fixture
def library(empty_context: AppContext) -> AppContext:
    add(
        empty_context,
        Collection.TECHNIQUES,
        "",
        NewDocument("spacing", "Spaced repetition", "Review words after growing gaps of time."),
        NewDocument("recall", "Active recall", "Try to remember before looking at the answer."),
    )
    add(
        empty_context,
        Collection.GRAMMAR,
        "es",
        NewDocument("ser-estar", "Ser and estar", "Use estar for places and moods.", "A2"),
        NewDocument("acentos", "Accents", "Words like canción carry a written accent.", "A1"),
    )
    add(
        empty_context, Collection.GRAMMAR, "fr", NewDocument("etre", "Être", "Use être for places.")
    )
    return empty_context


def add(context: AppContext, collection: Collection, language: str, *documents: NewDocument):
    replace_documents(context.sessions, context.embedder, collection, language, documents)


def keys(context: AppContext, query: str, **options) -> list[str]:
    with context.sessions() as session:
        return [document.key for document in search(session, context.embedder, query, **options)]


@pytest.mark.parametrize("mode", SearchMode)
def test_each_mode_finds_the_right_document(library: AppContext, mode: SearchMode):
    assert keys(library, "gaps of time", mode=mode)[0] == "spacing"


def test_only_the_requested_language_is_searched(library: AppContext):
    spanish = keys(library, "places", language="es", limit=10)
    assert {"ser-estar", "spacing"} <= set(spanish)
    assert "etre" not in spanish
    only_grammar = keys(library, "places", language="es", collections=[Collection.GRAMMAR])
    assert set(only_grammar) == {"ser-estar", "acentos"}


def test_keyword_search_forgives_endings_accents_and_punctuation(library: AppContext):
    options = {"mode": SearchMode.KEYWORD, "language": "es"}
    assert keys(library, "reviewing", **options) == ["spacing"]
    assert keys(library, "cancion", **options) == ["acentos"]
    assert keys(library, 'NOT "estar" AND (moods) -- *', **options)[0] == "ser-estar"
    assert keys(library, "?!", **options) == []


def test_a_long_document_is_found_once(library: AppContext):
    long_text = "Cats sleep all day. " * 6 + "Dolphins swim in the sea. " + "Cats eat fish. " * 6
    add(library, Collection.GRAMMAR, "es", NewDocument("animals", "Animals", long_text))
    assert keys(library, "dolphins in the sea", language="es", limit=1) == ["animals"]
    assert keys(library, "cats", language="es", limit=10).count("animals") == 1


def test_replacing_a_collection_leaves_nothing_behind(library: AppContext):
    add(library, Collection.GRAMMAR, "es", NewDocument("new", "New note", "Entirely different."))
    assert "ser-estar" not in keys(library, "estar accent", language="es", limit=10)
    assert "etre" in keys(library, "places", language="fr")
    with library.sessions() as session:
        chunks = session.scalar(select(func.count()).select_from(Chunk))
        for table in ("chunk_vectors", "chunk_keywords"):
            assert session.scalar(text(f"SELECT count(*) FROM {table}")) == chunks
