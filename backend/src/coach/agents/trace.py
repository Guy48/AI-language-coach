"""A record of what the agents did, shown as "How this was made"."""

import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from pydantic import BaseModel


class Action(StrEnum):
    MODEL = "model"
    TOOL = "tool"
    DECISION = "decision"
    CHECK = "check"
    # A model couldn't do its part, so code did.
    BACKUP = "backup"


class Step(BaseModel):
    # The agent, or "code".
    agent: str
    action: Action
    summary: str
    detail: dict[str, Any]
    duration_ms: int = 0


@dataclass
class Trace:
    steps: list[Step] = field(default_factory=list)

    def add(self, agent: str, action: Action, summary: str, **detail: Any) -> Step:
        step = Step(agent=agent, action=action, summary=summary, detail=detail)
        self.steps.append(step)
        return step

    @contextmanager
    def timed(self, agent: str, action: Action, summary: str, **detail: Any) -> Iterator[Step]:
        """Add a step, and measure how long the work in it takes."""
        step = self.add(agent, action, summary, **detail)
        started = time.perf_counter()
        try:
            yield step
        finally:
            step.duration_ms = round((time.perf_counter() - started) * 1000)

    def to_json(self) -> list[dict[str, Any]]:
        return [step.model_dump(mode="json") for step in self.steps]
