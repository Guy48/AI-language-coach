"""Splitting documents into pieces the embedding model can read in full."""

import re
from collections.abc import Callable


def chunk(title: str, text: str, count_tokens: Callable[[str], int], max_tokens: int) -> list[str]:
    """Split on sentences and start every piece with the title.

    The embedding model silently ignores anything past its limit, so each piece must fit. The
    title gives a piece from the middle of a document its topic. Neighbouring pieces share a
    sentence, so an idea that crosses a boundary stays findable.
    """
    sentences = [
        sentence
        for block in re.split(r"\n+", text)
        for sentence in re.split(r"(?<=[.!?])\s+", block.strip())
        if sentence
    ]
    pieces: list[str] = []
    current: list[str] = []
    for sentence in sentences:
        if current and count_tokens(_join(title, [*current, sentence])) > max_tokens:
            pieces.append(_join(title, current))
            overlap = current[-1:]
            fits = count_tokens(_join(title, [*overlap, sentence])) <= max_tokens
            current = overlap if fits else []
        current.append(sentence)
        if len(current) == 1 and count_tokens(_join(title, current)) > max_tokens:
            *full, rest = _split_long(title, sentence, count_tokens, max_tokens)
            pieces += [_join(title, [part]) for part in full]
            current = [rest]
    if current:
        pieces.append(_join(title, current))
    return pieces or [title]


def _split_long(
    title: str, sentence: str, count_tokens: Callable[[str], int], max_tokens: int
) -> list[str]:
    """Break up a single sentence that is too long by itself."""
    parts: list[str] = []
    words: list[str] = []
    for word in sentence.split():
        if words and count_tokens(_join(title, [" ".join([*words, word])])) > max_tokens:
            parts.append(" ".join(words))
            words = []
        words.append(word)
    return [*parts, " ".join(words)]


def _join(title: str, sentences: list[str]) -> str:
    return f"{title}: {' '.join(sentences)}"
