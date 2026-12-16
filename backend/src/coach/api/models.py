"""Choosing models, storing provider keys and testing connections."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field, SecretStr

from coach.context import AppContext
from coach.llm.base import Effort
from coach.llm.check import WordCard, check_model
from coach.llm.registry import PROVIDERS, KeySource
from coach.services import model_settings
from coach.services.model_settings import AgentRole, ModelChoice

router = APIRouter(tags=["models"])


def get_context(request: Request) -> AppContext:
    return request.app.state.context


Context = Annotated[AppContext, Depends(get_context)]


class ProviderOut(BaseModel):
    id: str
    label: str
    cloud: bool
    key: KeySource
    default_model: str | None


class ModelOut(BaseModel):
    name: str
    local: bool


class KeyIn(BaseModel):
    # SecretStr keeps the key out of logs and error messages.
    key: SecretStr = Field(min_length=1)


class ChoiceIn(BaseModel):
    provider: str
    model: str = Field(min_length=1, max_length=200)
    effort: Effort | None = None


class AgentOut(ChoiceIn):
    # Why this agent can't run with the current settings, if it can't.
    problem: Literal["needs_key", "blocked_by_local_only"] | None


class ModelSettingsOut(BaseModel):
    local_only: bool
    agents: dict[AgentRole, AgentOut]


class LocalOnlyIn(BaseModel):
    enabled: bool


class CheckOut(BaseModel):
    card: WordCard
    served_model: str
    attempts: int
    latency_ms: int


@router.get("/providers")
def list_providers(context: Context) -> list[ProviderOut]:
    return [
        ProviderOut(
            id=info.id,
            label=info.label,
            cloud=info.cloud,
            key=context.registry.key_source(info.id),
            default_model=info.default_model,
        )
        for info in PROVIDERS.values()
    ]


@router.put("/providers/{provider_id}/key", status_code=204)
def save_key(provider_id: str, body: KeyIn, context: Context) -> None:
    context.registry.set_key(provider_id, body.key.get_secret_value().strip())


@router.delete("/providers/{provider_id}/key", status_code=204)
def delete_key(provider_id: str, context: Context) -> None:
    context.registry.delete_key(provider_id)


@router.get("/providers/{provider_id}/models")
async def list_models(provider_id: str, context: Context) -> list[ModelOut]:
    provider = context.registry.get(provider_id)
    return [
        ModelOut(name=name, local=await provider.runs_locally(name))
        for name in await provider.list_models()
    ]


@router.post("/models/check")
async def check(body: ChoiceIn, context: Context) -> CheckOut:
    """Send one small request to the model. Cloud models charge for it."""
    result = await check_model(context.gateway, ModelChoice(**body.model_dump()))
    return CheckOut(**vars(result))


@router.get("/settings/models")
def get_model_settings(context: Context) -> ModelSettingsOut:
    with context.sessions() as session:
        local_only = model_settings.is_local_only(session)
        choices = {agent: model_settings.get_choice(session, agent) for agent in AgentRole}
    return ModelSettingsOut(
        local_only=local_only,
        agents={
            agent: AgentOut(**vars(choice), problem=_problem(context, choice, local_only))
            for agent, choice in choices.items()
        },
    )


@router.put("/settings/models/local-only")
def set_local_only(body: LocalOnlyIn, context: Context) -> ModelSettingsOut:
    with context.sessions.begin() as session:
        model_settings.set_local_only(session, body.enabled)
    return get_model_settings(context)


@router.put("/settings/models/agents/{agent}")
def set_agent_model(agent: AgentRole, body: ChoiceIn, context: Context) -> ModelSettingsOut:
    context.registry.info(body.provider)  # rejects unknown providers
    with context.sessions.begin() as session:
        model_settings.set_choice(session, agent, ModelChoice(**body.model_dump()))
    return get_model_settings(context)


def _problem(
    context: AppContext, choice: ModelChoice, local_only: bool
) -> Literal["needs_key", "blocked_by_local_only"] | None:
    if local_only and context.registry.info(choice.provider).cloud:
        return "blocked_by_local_only"
    if context.registry.key_source(choice.provider) is KeySource.MISSING:
        return "needs_key"
    return None
