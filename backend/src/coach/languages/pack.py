"""Reads what a language needs from its folder."""

from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, HttpUrl

from coach.services.errors import NotFoundError


class Download(BaseModel):
    """One file to fetch, with everything the user needs to know before agreeing to it."""

    model_config = ConfigDict(extra="forbid")

    title: str
    purpose: str
    url: HttpUrl
    size_mb: float = Field(gt=0)
    source: str
    licence: str
    licence_url: HttpUrl


class Downloads(BaseModel):
    """The files every language needs. All languages use the same formats."""

    model_config = ConfigDict(extra="forbid")

    # FrequencyWords: "word count" on each line, most common first.
    frequency: Download
    # Wiktionary extracted by Kaikki: one gzipped JSON object on each line.
    dictionary: Download
    # Tatoeba: bzipped "id, language, text" lines.
    sentences: Download
    # Tatoeba: the same, in English.
    translations: Download
    # Tatoeba: bzipped "sentence id, translation id" lines.
    translation_links: Download

    def by_name(self) -> dict[str, Download]:
        return {name: getattr(self, name) for name in type(self).model_fields}


class Manifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(pattern=r"^[a-z]{2,3}$")
    name: str
    native_name: str
    vocabulary_size: int = Field(gt=0)
    downloads: Downloads


class GrammarNote(BaseModel):
    key: str
    title: str
    level: str = Field(pattern=r"^[ABC][12]$")
    text: str


@dataclass(frozen=True)
class LanguagePack:
    folder: Path
    manifest: Manifest

    @property
    def code(self) -> str:
        return self.manifest.code

    @cached_property
    def grammar(self) -> list[GrammarNote]:
        return [_read_note(path) for path in sorted((self.folder / "grammar").glob("*.md"))]


def load_packs(folder: Path) -> dict[str, LanguagePack]:
    """Every language the app offers, by code."""
    packs = {}
    for path in sorted(folder.glob("*/language.yaml")):
        manifest = Manifest.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
        if manifest.code != path.parent.name:
            raise ValueError(f"{path} has the code {manifest.code}, which must match its folder")
        packs[manifest.code] = LanguagePack(path.parent, manifest)
    return packs


def get_pack(packs: dict[str, LanguagePack], code: str) -> LanguagePack:
    if code not in packs:
        raise NotFoundError(f"The app doesn't offer a language with the code {code}")
    return packs[code]


def _read_note(path: Path) -> GrammarNote:
    """A note starts with its title and level between two --- lines."""
    _, header, text = path.read_text(encoding="utf-8").split("---\n", 2)
    return GrammarNote(key=path.stem, text=text.strip(), **yaml.safe_load(header))
