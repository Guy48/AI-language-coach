import pytest
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from coach.config import get_settings
from coach.db.models import Chunk
from coach.rag.chunking import chunk
from coach.rag.index import Collection, NewDocument, prepare, replace_documents
from coach.rag.search import SearchMode, search
from coach.rag.techniques import load_sources, parse_techniques
from coach.services.errors import NotReadyError
from tests.fake_language import FakeEmbedder

EMBEDDER = FakeEmbedder()


def count(text: str) -> int:
    return len(text.split())


# --- Parsing ---------------------------------------------------------------------------


def test_the_real_techniques_file():
    settings = get_settings()
    sources = load_sources(settings.content_dir / "sources.yaml")
    techniques = parse_techniques(settings.techniques_file.read_text(encoding="utf-8"), sources)

    assert [t.number for t in techniques] == list(range(1, 11))
    assert all(t.references for t in techniques)
    cited = {reference.source.id for t in techniques for reference in t.references}
    assert cited == {source.id for source in sources}
    assert len(cited) == 18
    everything = " ".join(
        [t.what + t.why + r.note + r.source.url for t in techniques for r in t.references]
    )
    for leftover in ("utm_source", "Wiley Online Library", "Cambridge Core"):
        assert leftover not in everything


def test_a_paper_missing_from_the_source_list_is_an_error():
    markdown = "### **1. New idea**\n\n**What:** x\n\n**Why:** y\n\n- [A](https://doi.org/10.1/x)\n"
    with pytest.raises(ValueError, match=r"isn't in sources\.yaml"):
        parse_techniques(markdown, [])


# --- Chunking --------------------------------------------------------------------------


def test_short_text_stays_whole():
    assert chunk("Cats", "They sleep. A lot.", count, 20) == ["Cats: They sleep. A lot."]
    assert chunk("Cats", "", count, 20) == ["Cats"]


def test_every_piece_fits_and_nothing_is_lost():
    sentences = [f"Sentence {i} has {'some ' * (i % 7)}words." for i in range(30)]
    long_one = " ".join(f"word{i}" for i in range(50)) + "."
    pieces = chunk("Title", "\n".join([*sentences, long_one, "The end."]), count, 12)

    assert all(count(piece) <= 12 for piece in pieces)
    assert all(piece.startswith("Title: ") for piece in pieces)
    joined = " ".join(pieces)
    assert all(word in joined for word in [*(s.split()[1] for s in sentences), "word49.", "end."])


def test_neighbouring_pieces_share_a_sentence():
    first, second = chunk("T", "One two three. Four five six. Seven eight nine.", count, 8)
    assert first.endswith("Four five six.")
    assert second.startswith("T: Four five six.")


# --- Indexing and search ---------------------------------------------------------------


def add(session: Session, collection: Collection, language: str, *documents: NewDocument) -> None:
    prepared = prepare(EMBEDDER, documents)
    replace_documents(session, EMBEDDER, collection, language, prepared)


@pytest.fixture
def library(session: Session) -> Session:
    add(
        session,
        Collection.TECHNIQUES,
        "",
        NewDocument("spacing", "Spaced repetition", "Review words after growing gaps of time."),
        NewDocument("recall", "Active recall", "Try to remember before looking at the answer."),
    )
    add(
        session,
        Collection.GRAMMAR,
        "es",
        NewDocument("ser-estar", "Ser and estar", "Use estar for places and moods.", "A2"),
        NewDocument("acentos", "Accents", "Words like canción carry a written accent.", "A1"),
    )
    add(
        session, Collection.GRAMMAR, "fr", NewDocument("etre", "Être", "Use être for places.", "A1")
    )
    return session


def keys(session: Session, query: str, **options) -> list[str]:
    return [p.document.key for p in search(session, EMBEDDER, query, **options)]


@pytest.mark.parametrize("mode", SearchMode)
def test_each_mode_finds_the_right_document(library: Session, mode: SearchMode):
    assert keys(library, "gaps of time", mode=mode)[0] == "spacing"


def test_only_the_requested_languages_are_searched(library: Session):
    assert "etre" not in keys(library, "places", languages=["es"], limit=10)
    assert "ser-estar" not in keys(library, "places", languages=["fr"], limit=10)
    both = keys(library, "places", languages=["es", "fr"], limit=10)
    assert {"etre", "ser-estar", "spacing"} <= set(both)
    grammar_only = keys(library, "places", languages=["es"], collections=[Collection.GRAMMAR])
    assert set(grammar_only) == {"ser-estar", "acentos"}


def test_keyword_search_forgives_endings_accents_and_punctuation(library: Session):
    options = {"mode": SearchMode.KEYWORD, "languages": ["es"]}
    assert keys(library, "reviewing", **options) == ["spacing"]
    assert keys(library, "cancion", **options) == ["acentos"]
    assert keys(library, 'NOT "estar" AND (moods) -- *', **options)[0] == "ser-estar"
    assert keys(library, "?!", **options) == []


def test_a_long_document_appears_once_with_its_best_piece(session: Session):
    text_ = "Cats sleep all day long. " * 6 + "Dolphins swim in the sea. " + "Cats eat fish. " * 6
    add(session, Collection.GRAMMAR, "es", NewDocument("animals", "Animals", text_))
    [passage] = search(session, EMBEDDER, "dolphins in the sea", languages=["es"])
    assert passage.document.text == text_
    assert "Dolphins" in passage.matched_text


def test_replacing_a_collection_leaves_nothing_behind(library: Session):
    add(library, Collection.GRAMMAR, "es", NewDocument("new", "New note", "Entirely different."))
    assert keys(library, "estar accent", languages=["es"], limit=10).count("ser-estar") == 0
    chunks = library.scalar(select(func.count()).select_from(Chunk))
    for table in ("chunk_vectors", "chunk_keywords"):
        assert library.scalar(text(f"SELECT count(*) FROM {table}")) == chunks
    assert "etre" in keys(library, "places", languages=["fr"])


def test_searching_before_anything_is_installed(session: Session):
    with pytest.raises(NotReadyError, match="Choose a language"):
        search(session, EMBEDDER, "anything")


def test_vectors_from_another_model_are_never_compared(library: Session):
    other = FakeEmbedder()
    other.name = "other"
    with pytest.raises(NotReadyError, match="search model has changed"):
        search(library, other, "anything")
