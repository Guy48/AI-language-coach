"""How often each search method finds the right document."""

import time
from dataclasses import dataclass, field
from pathlib import Path
from statistics import mean, median

import yaml
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from coach.db.models import Document
from coach.rag.embed import Embedder
from coach.rag.index import KNOWLEDGE, Collection
from coach.rag.search import SearchMode, search

TOP = 5
# Far enough to see whether a miss was close.
DEPTH = 20


class Case(BaseModel):
    ask: str
    # "collection/key" of every document that answers the question.
    find: list[str]

    @property
    def collections(self) -> tuple[Collection, ...]:
        """Agents look up words with a different tool from everything else."""
        words = all(key.startswith(Collection.VOCABULARY) for key in self.find)
        return (Collection.VOCABULARY,) if words else KNOWLEDGE


class Cases(BaseModel):
    # Seen while building the search, so a good score here proves little.
    development: list[Case]
    # Written afterwards. Don't tune the search on these.
    held_out: list[Case]


@dataclass
class ModeReport:
    mode: SearchMode
    # The position of the first right document for each case, or None past DEPTH.
    positions: list[int | None] = field(default_factory=list)
    milliseconds: list[float] = field(default_factory=list)

    def recall(self, top: int) -> float:
        return mean(position is not None and position <= top for position in self.positions)

    @property
    def mean_reciprocal_rank(self) -> float:
        return mean(1 / position if position else 0 for position in self.positions)


def load_cases(*paths: Path) -> Cases:
    """Combine the shared questions with those of a language, which may not have any."""
    files = [
        Cases.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
        for path in paths
        if path.exists()
    ]
    return Cases(
        development=[case for file in files for case in file.development],
        held_out=[case for file in files for case in file.held_out],
    )


def missing_documents(session: Session, cases: Cases, language: str) -> set[str]:
    """Answers that aren't in the knowledge base, which would make a case unfair."""
    known = session.execute(
        select(Document.collection, Document.key).where(Document.language.in_(["", language]))
    )
    wanted = {key for case in [*cases.development, *cases.held_out] for key in case.find}
    return wanted - {f"{collection}/{key}" for collection, key in known}


def compare(session: Session, embedder: Embedder, cases: Cases, language: str) -> str:
    """Run every search method on both sets and describe the results in Markdown."""
    parts = []
    for title, group in (("Held-out", cases.held_out), ("Development", cases.development)):
        reports = [evaluate(session, embedder, group, language, mode) for mode in SearchMode]
        parts.append(_to_markdown(f"{title} questions ({len(group)})", reports, group))
    return "\n".join(parts)


def evaluate(
    session: Session, embedder: Embedder, cases: list[Case], language: str, mode: SearchMode
) -> ModeReport:
    report = ModeReport(mode)
    for case in cases:
        started = time.perf_counter()
        passages = search(
            session,
            embedder,
            case.ask,
            languages=[language],
            collections=case.collections,
            limit=DEPTH,
            mode=mode,
        )
        report.milliseconds.append((time.perf_counter() - started) * 1000)
        found = [f"{p.document.collection}/{p.document.key}" for p in passages]
        hits = [position for position, key in enumerate(found, start=1) if key in case.find]
        report.positions.append(hits[0] if hits else None)
    return report


def _to_markdown(title: str, reports: list[ModeReport], cases: list[Case]) -> str:
    lines = [
        f"## {title}",
        "",
        f"| Search | Right document first | In the top {TOP} | Mean reciprocal rank | Time |",
        "|---|---|---|---|---|",
    ]
    lines += [
        f"| {r.mode.value} | {r.recall(1):.0%} | {r.recall(TOP):.0%} "
        f"| {r.mean_reciprocal_rank:.2f} | {median(r.milliseconds):.0f} ms |"
        for r in reports
    ]
    for report in reports:
        missed = [
            f"- {case.ask} ({f'position {position}' if position else 'not found'})"
            for case, position in zip(cases, report.positions, strict=True)
            if position is None or position > TOP
        ]
        lines += ["", f"Missed by {report.mode.value} search:", "", *(missed or ["- None"])]
    return "\n".join(lines) + "\n"
