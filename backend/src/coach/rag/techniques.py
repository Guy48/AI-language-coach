"""The learning techniques and the papers behind them, from content/techniques.yaml."""

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import yaml
from pydantic import BaseModel, computed_field

from coach.db.models import Document
from coach.rag.index import Collection


class Source(BaseModel):
    """A research paper."""

    id: str
    doi: str
    authors: str
    year: int
    title: str
    journal: str
    note: str = ""

    @computed_field
    @property
    def url(self) -> str:
        return f"https://doi.org/{self.doi}"


class Technique(BaseModel):
    """A learning technique that exercises are built on."""

    key: str
    name: str
    what: str
    why: str
    sources: list[Source]


@dataclass(frozen=True)
class Research:
    techniques: dict[str, Technique]
    sources: dict[str, Source]

    def find_sources(self, ids: Iterable[str]) -> list[Source]:
        return [self.sources[id] for id in ids if id in self.sources]

    def sources_of(self, document: Document) -> list[Source]:
        """The papers to cite for a document that a search found."""
        if document.collection == Collection.RESEARCH:
            return self.find_sources([document.key])
        if document.collection == Collection.TECHNIQUES and document.key in self.techniques:
            return self.techniques[document.key].sources
        return []


def load_research(path: Path) -> Research:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    sources = {item["id"]: Source(**item) for item in data["sources"]}
    techniques = {
        item["key"]: Technique(**item | {"sources": [sources[id] for id in item["sources"]]})
        for item in data["techniques"]
    }
    return Research(techniques, sources)
