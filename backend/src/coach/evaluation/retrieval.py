"""How often each search method finds the right document."""

from pathlib import Path
from statistics import mean

import yaml
from pydantic import BaseModel
from sqlalchemy.orm import Session

from coach.rag.embed import Embedder
from coach.rag.search import SearchMode, search

TOP = 5


class Case(BaseModel):
    ask: str
    # "collection/key" of every document that answers the question.
    find: list[str]


class Cases(BaseModel):
    # Seen while building the search, so a good score here proves little.
    development: list[Case]
    # Written afterwards, and never used to tune the search.
    held_out: list[Case]


def load_cases(*paths: Path) -> Cases:
    """Combine the questions about learning with those about one language, if it has any."""
    files = [
        Cases.model_validate(yaml.safe_load(path.read_text("utf-8")))
        for path in paths
        if path.exists()
    ]
    return Cases(
        development=[case for file in files for case in file.development],
        held_out=[case for file in files for case in file.held_out],
    )


def compare(session: Session, embedder: Embedder, cases: Cases, language: str) -> str:
    """Run every search method on both sets, and describe the results in Markdown."""
    lines = ["# Retrieval quality", ""]
    for title, group in (("Held-out", cases.held_out), ("Development", cases.development)):
        lines += [
            f"## {title} questions ({len(group)})",
            "",
            f"| Search | Right document first | In the top {TOP} |",
            "|---|---|---|",
        ]
        missed = []
        for mode in SearchMode:
            positions = [_position(session, embedder, case, language, mode) for case in group]
            first, found = (mean(p <= top for p in positions) for top in (1, TOP))
            lines.append(f"| {mode} | {first:.0%} | {found:.0%} |")
            if mode == SearchMode.HYBRID:
                missed = [c.ask for c, p in zip(group, positions, strict=True) if p > TOP]
        lines += ["", "Missed by hybrid search:", "", *(f"- {ask}" for ask in missed), ""]
    return "\n".join(lines)


def _position(
    session: Session, embedder: Embedder, case: Case, language: str, mode: SearchMode
) -> int:
    """Where the first right document is, or just past the end if it isn't there."""
    found = search(session, embedder, case.ask, language=language, limit=TOP, mode=mode)
    keys = [f"{document.collection}/{document.key}" for document in found]
    return next((n for n, key in enumerate(keys, start=1) if key in case.find), TOP + 1)
