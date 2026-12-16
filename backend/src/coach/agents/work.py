"""What every step of a graph can reach."""

import json
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from typing import Any

from coach.agents.agent import Agent, open_agent
from coach.agents.trace import Trace
from coach.context import AppContext
from coach.exercises.catalog import ExerciseType
from coach.services.model_settings import AgentRole

# The "agent" shown for steps that no model took part in.
CODE = "code"


@dataclass(frozen=True)
class Work:
    app: AppContext
    trace: Trace
    learner_id: int
    language: str
    exercise: ExerciseType

    @property
    def language_name(self) -> str:
        return self.app.packs[self.language].manifest.name

    def agent(self, role: AgentRole) -> AbstractAsyncContextManager[Agent]:
        return open_agent(self.app, role, self.learner_id, self.trace)


def to_json(value: Any) -> str:
    """For prompts. Keeps accents readable, which also uses fewer tokens."""
    return json.dumps(value, ensure_ascii=False)
