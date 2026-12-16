"""Which model each agent uses, and whether cloud models are allowed at all."""

from dataclasses import dataclass
from enum import StrEnum

from sqlalchemy.orm import Session

from coach.db.models import AgentModel, AppSettings
from coach.llm.base import Effort


class AgentRole(StrEnum):
    LEARNING = "learning"
    RETRIEVAL = "retrieval"
    GENERATION = "generation"
    EVALUATION = "evaluation"


@dataclass(frozen=True)
class ModelChoice:
    provider: str
    model: str
    effort: Effort | None = None


# Choosing what to practise and searching are routine. Writing and grading Spanish are not.
DEFAULTS = {
    AgentRole.LEARNING: ModelChoice("anthropic", "claude-opus-5-5", "low"),
    AgentRole.RETRIEVAL: ModelChoice("anthropic", "claude-opus-5-5", "low"),
    AgentRole.GENERATION: ModelChoice("anthropic", "claude-opus-5-5", "medium"),
    AgentRole.EVALUATION: ModelChoice("anthropic", "claude-opus-5-5", "medium"),
}


def get_choice(session: Session, agent: AgentRole) -> ModelChoice:
    row = session.get(AgentModel, agent.value)
    if row is None:
        return DEFAULTS[agent]
    return ModelChoice(row.provider, row.model, row.effort)  # pyright: ignore[reportArgumentType]


def set_choice(session: Session, agent: AgentRole, choice: ModelChoice) -> None:
    session.merge(AgentModel(agent=agent.value, **vars(choice)))


def is_local_only(session: Session) -> bool:
    row = session.get(AppSettings, 1)
    return row is not None and row.local_only


def set_local_only(session: Session, enabled: bool) -> None:
    session.merge(AppSettings(id=1, local_only=enabled))
