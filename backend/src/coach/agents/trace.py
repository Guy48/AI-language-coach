"""A record of what happened while an exercise was made or graded."""

import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from sqlalchemy.orm import Session

from coach.db.models import AgentStep

# Long results are cut in the record. The agents still get them in full.
MAX_TEXT = 600


class Action(StrEnum):
    MODEL = "model"
    TOOL = "tool"
    DECISION = "decision"
    CHECK = "check"
    # A model couldn't do its part, so code did.
    BACKUP = "backup"


@dataclass
class Step:
    agent: str
    action: Action
    summary: str
    detail: dict[str, Any] = field(default_factory=dict)
    duration_ms: int = 0


@dataclass
class Trace:
    steps: list[Step] = field(default_factory=list)

    def add(self, agent: str, action: Action, summary: str, **detail: Any) -> Step:
        step = Step(agent, action, summary, {key: _shorten(value) for key, value in detail.items()})
        self.steps.append(step)
        return step

    @contextmanager
    def timed(self, agent: str, action: Action, summary: str, **detail: Any) -> Iterator[Step]:
        """Shows up while the work is still going on, then gets its duration."""
        step = self.add(agent, action, summary, **detail)
        started = time.perf_counter()
        try:
            yield step
        finally:
            step.duration_ms = round((time.perf_counter() - started) * 1000)

    def save(self, session: Session, exercise_id: int) -> None:
        session.add_all(AgentStep(exercise_id=exercise_id, **vars(step)) for step in self.steps)


def _shorten(value: Any) -> Any:
    return value[:MAX_TEXT] + "…" if isinstance(value, str) and len(value) > MAX_TEXT else value
