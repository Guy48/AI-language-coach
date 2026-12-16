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


# Free on Google's free tier, so a new user can try every agent without paying. Each agent can
# be switched to any other provider or model.
DEFAULTS = {agent: ModelChoice("gemini", "gemini-3.5-flash-lite") for agent in AgentRole}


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
