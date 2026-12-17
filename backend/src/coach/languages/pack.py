"""Reads what a language needs from its folder in languages/."""

from dataclasses import dataclass, field
from pathlib import Path

import yaml
from pydantic import BaseModel, HttpUrl

from coach.services.errors import NotFoundError


class Download(BaseModel):
    """One file to fetch, with what the user needs to know before agreeing to it."""

    title: str
    purpose: str
    url: HttpUrl
    size_mb: float
    source: str
    licence: str
    licence_url: HttpUrl


class GrammarNote(BaseModel):
    key: str
    title: str
    level: str
    text: str


class Meaning(BaseModel):
    pos: str
    gloss: str


@dataclass(frozen=True)
class LanguagePack:
    code: str
    name: str
    native_name: str
    greeting: str
    vocabulary_size: int
    # frequency, dictionary, sentences, translations and translation_links.
    downloads: dict[str, Download]
    grammar: list[GrammarNote]
    # Corrections to the vocabulary: what a common word means, and rare words that look like a
    # form of a common one.
    meanings: dict[str, Meaning] = field(default_factory=dict)
    leave_out: list[str] = field(default_factory=list)


def load_packs(folder: Path) -> dict[str, LanguagePack]:
    """Every language the app offers, by code. The folder name is the code."""
    return {path.parent.name: _load_pack(path) for path in sorted(folder.glob("*/language.yaml"))}


def get_pack(packs: dict[str, LanguagePack], code: str) -> LanguagePack:
    if code not in packs:
        raise NotFoundError(f"The app doesn't offer a language with the code {code}")
    return packs[code]


def _load_pack(path: Path) -> LanguagePack:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    downloads = {name: Download(**item) for name, item in data.pop("downloads").items()}
    meanings = {word: Meaning(**item) for word, item in data.pop("meanings", {}).items()}
    notes = [_read_note(note) for note in sorted((path.parent / "grammar").glob("*.md"))]
    return LanguagePack(
        code=path.parent.name, downloads=downloads, grammar=notes, meanings=meanings, **data
    )


def _read_note(path: Path) -> GrammarNote:
    """A note starts with its title and level between two --- lines."""
    _, header, text = path.read_text(encoding="utf-8").split("---\n", 2)
    return GrammarNote(key=path.stem, text=text.strip(), **yaml.safe_load(header))
