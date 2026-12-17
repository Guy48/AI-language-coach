"""Choosing the AI model."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict

from coach.api.context import Context
from coach.llm import PROVIDERS, ModelError, Models, has_key, installed_models

router = APIRouter(tags=["model"])


class ProviderOut(BaseModel):
    key: str
    name: str
    # Models to suggest. For Ollama, the ones on this computer.
    models: list[str]
    needs_key: bool
    # The key itself never leaves the server.
    has_key: bool
    key_url: str


class ModelOut(BaseModel):
    provider: str
    model: str
    # False when its key is missing. Only word reviews work then.
    is_ready: bool
    providers: list[ProviderOut]


class ModelIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    provider: str
    model: str
    # Empty to keep the one that is saved.
    api_key: str = ""


@router.get("/model")
async def get_model(context: Context) -> ModelOut:
    return await _describe(context.models)


@router.put("/model")
async def choose_model(body: ModelIn, context: Context) -> ModelOut:
    """Try a model, and switch to it if it works."""
    try:
        await context.models.choose(body.provider, body.model, body.api_key)
    except ModelError as error:
        raise HTTPException(400, str(error)) from error
    return await _describe(context.models)


async def _describe(models: Models) -> ModelOut:
    local = await installed_models()
    return ModelOut(
        provider=models.provider,
        model=models.model,
        is_ready=models.is_ready,
        providers=[
            ProviderOut(
                key=key,
                name=provider.name,
                models=local if key == "ollama" else list(provider.suggestions),
                needs_key=bool(provider.key_name),
                has_key=has_key(key),
                key_url=provider.key_url,
            )
            for key, provider in PROVIDERS.items()
        ],
    )
