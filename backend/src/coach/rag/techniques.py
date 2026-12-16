"""Reads the learning techniques and their research papers from content/techniques.yaml."""

from pathlib import Path

import yaml
from pydantic import BaseModel


class SourceRecord(BaseModel):
    id: str
    doi: str
    authors: str
    year: int
    title: str
    journal: str
    note: str = ""


class TechniqueRecord(BaseModel):
    key: str
    name: str
    what: str
    why: str
    sources: list[str]


class Research(BaseModel):
    techniques: list[TechniqueRecord]
    sources: list[SourceRecord]


def load_research(path: Path) -> Research:
    return Research.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
