"""Splitting documents into pieces that fit the embedding model."""

from coach.rag.chunking import chunk


def count(text: str) -> int:
    return len(text.split())


def test_short_text_stays_whole():
    assert chunk("Cats", "They sleep. A lot.", count, 20) == ["Cats: They sleep. A lot."]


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


def test_a_document_without_text_can_still_be_found_by_its_title():
    assert chunk("Cats", "", count, 20) == ["Cats"]
