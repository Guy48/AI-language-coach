"""Reads the ten techniques and their research links from language-learning-techniques.md."""

import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import yaml
from pydantic import BaseModel, TypeAdapter

HEADING = re.compile(r"^### \*\*(\d+)\. (.+?)\*\*\s*$", re.MULTILINE)
FIELD = r"^\*\*{name}:\*\*\s*(.+)$"
REFERENCE = re.compile(r"^- \[[^\]]+\]\(([^)]+)\)\.?[ \t]*(.*)$", re.MULTILINE)


class SourceRecord(BaseModel):
    id: str
    doi: str
    authors: str
    year: int
    title: str
    journal: str
    also_at: str | None = None

    @property
    def url(self) -> str:
        return f"https://doi.org/{self.doi}"


@dataclass(frozen=True)
class Reference:
    source: SourceRecord
    # What the techniques file says about the paper, such as its size.
    note: str


@dataclass(frozen=True)
class ParsedTechnique:
    number: int
    key: str
    name: str
    what: str
    why: str
    references: list[Reference]


def load_sources(path: Path) -> list[SourceRecord]:
    return TypeAdapter(list[SourceRecord]).validate_python(
        yaml.safe_load(path.read_text(encoding="utf-8"))
    )


def parse_techniques(markdown: str, sources: list[SourceRecord]) -> list[ParsedTechnique]:
    """Anything that isn't a heading, What, Why or linked paper is ignored.

    The file has stray lines from where it was copied, such as "Wiley Online Library+1".
    """
    by_address = {_address(source.url): source for source in sources}
    by_address |= {_address(source.also_at): source for source in sources if source.also_at}

    headings = list(HEADING.finditer(markdown))
    ends = [heading.start() for heading in headings[1:]] + [len(markdown)]
    techniques = []
    for heading, end in zip(headings, ends, strict=True):
        name, body = heading[2], markdown[heading.end() : end]
        references = []
        for link, note in REFERENCE.findall(body):
            if _address(link) not in by_address:
                raise ValueError(f"“{name}” links to {link}, which isn't in sources.yaml")
            references.append(Reference(by_address[_address(link)], note.strip()))
        techniques.append(
            ParsedTechnique(
                number=int(heading[1]),
                key=_slug(name.split(" (")[0]),
                name=name,
                what=_field(body, "What", name),
                why=_field(body, "Why", name),
                references=references,
            )
        )
    return techniques


def _field(body: str, field: str, technique: str) -> str:
    match = re.search(FIELD.format(name=field), body, re.MULTILINE)
    if match is None:
        raise ValueError(f"“{technique}” has no {field} line")
    return match[1].strip()


def _address(url: str) -> str:
    """The part of a link that identifies the paper, without tracking parameters."""
    parts = urlsplit(url)
    return f"{parts.netloc}{parts.path}".lower()


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
