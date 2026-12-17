"""The only place that talks to language models. LangChain handles the different providers."""

import asyncio
import logging
import os
import re
from collections.abc import Awaitable
from dataclasses import dataclass, field
from typing import Any

import ollama
from dotenv import set_key
from langchain.chat_models import BaseChatModel, init_chat_model
from langchain.messages import AIMessage, AnyMessage, HumanMessage
from pydantic import BaseModel

from coach.config import Settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Provider:
    name: str
    # The line in .env with its API key, and where to get one. Local models need no key.
    key_name: str = ""
    key_url: str = ""
    suggestions: tuple[str, ...] = ()
    # How many seconds a model gets for each reply.
    timeout: float = 120
    # Extra options for LangChain.
    options: dict[str, Any] = field(default_factory=dict)


# The keys are LangChain's names.
PROVIDERS = {
    "google_genai": Provider(
        name="Google Gemini",
        key_name="GOOGLE_API_KEY",
        key_url="https://aistudio.google.com/api-keys",
        suggestions=("gemini-3.5-flash-lite", "gemini-3.8-flash"),
    ),
    "openai": Provider(
        name="OpenAI",
        key_name="OPENAI_API_KEY",
        key_url="https://platform.openai.com/api-keys",
        suggestions=("gpt-6-luna", "gpt-6.2-sol"),
    ),
    "anthropic": Provider(
        name="Anthropic Claude",
        key_name="ANTHROPIC_API_KEY",
        key_url="https://platform.claude.com/settings/keys",
        suggestions=("claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5"),
    ),
    # Small local models can think for minutes about a question that takes a second to answer.
    "ollama": Provider(name="Ollama, on this computer", timeout=600, options={"reasoning": False}),
}


class ModelError(Exception):
    """The model gave no usable reply."""


class Trial(BaseModel):
    """A tiny reply, to find out whether a model works."""

    works: bool


@dataclass(frozen=True)
class OpenModel:
    """One model, ready to be asked."""

    provider: Provider
    name: str
    client: BaseChatModel

    async def chat(self, messages: list[AnyMessage], tools: list[dict[str, Any]]) -> AIMessage:
        return await self._reply(self.client.bind_tools(tools).ainvoke(messages))

    async def write[T: BaseModel](
        self, output_type: type[T], messages: list[AnyMessage]
    ) -> tuple[T, AIMessage]:
        model = self.client.with_structured_output(
            output_type, method="json_schema", include_raw=True
        )
        reply = await self._reply(model.ainvoke(messages))
        if reply["parsed"] is None:
            raise ModelError(f"The reply had the wrong format: {reply['parsing_error']}")
        return reply["parsed"], reply["raw"]

    async def _reply(self, request: Awaitable[Any]) -> Any:
        seconds = self.provider.timeout
        try:
            return await asyncio.wait_for(request, seconds)
        except TimeoutError as error:
            logger.warning("A model didn't answer in time")
            raise ModelError(f"The model didn't answer within {seconds:.0f} seconds.") from error
        except Exception as error:  # every provider has its own error types
            logger.warning("A model request failed: %s", error)
            raise ModelError(self._explain(error)) from error

    def _explain(self, error: Exception) -> str:
        """The common problems in plain words. The details are in the log."""
        # Gemini's own error is inside LangChain's.
        sources = (error, error.__cause__)
        codes = {getattr(e, name, None) for e in sources for name in ("status_code", "code")}
        if codes & {401, 403} or "api key not valid" in str(error).lower():
            return f"{self.provider.name} didn't accept the API key."
        if 404 in codes and self.provider.key_name:
            return f"{self.provider.name} has no model called {self.name}."
        if 404 in codes:
            return f"{self.name} isn't on this computer. Get it with: ollama pull {self.name}"
        if 429 in codes:
            return f"You've reached your limit at {self.provider.name}. Try again later."
        if codes & {500, 502, 503, 529}:
            return f"{self.provider.name} is too busy right now. Try again in a minute."
        return str(error)


class Models:
    """The model that every agent uses. It can be changed while the app is running."""

    def __init__(self, settings: Settings):
        self._env_file = settings.env_file
        self.provider, _, self.model = settings.model.partition(":")
        self._opened: OpenModel | None = None

    @property
    def is_ready(self) -> bool:
        return self.provider in PROVIDERS and has_key(self.provider)

    async def chat(self, messages: list[AnyMessage], tools: list[dict[str, Any]]) -> AIMessage:
        """Get a reply, which can ask for tools to be used."""
        return await self._current().chat(messages, tools)

    async def write[T: BaseModel](
        self, output_type: type[T], messages: list[AnyMessage]
    ) -> tuple[T, AIMessage]:
        """Get a reply as an `output_type`, along with the raw message."""
        return await self._current().write(output_type, messages)

    async def choose(self, provider: str, model: str, key: str = "") -> None:
        """Switch to another model if it works, and save it in .env for the next start."""
        opened = await self._try(provider, model, key)
        changes = {"COACH_MODEL": f"{provider}:{model}"}
        if key:
            changes[PROVIDERS[provider].key_name] = key
        for name, value in changes.items():
            set_key(self._env_file, name, value)
            os.environ[name] = value
        self.provider, self.model, self._opened = provider, model, opened

    async def _try(self, provider: str, model: str, key: str) -> OpenModel:
        opened = open_model(provider, model, key)
        await opened.write(Trial, [HumanMessage("This is a test. Set `works` to true.")])
        return opened

    def _current(self) -> OpenModel:
        if self._opened is None:
            self._opened = open_model(self.provider, self.model)
        return self._opened


def open_model(provider: str, model: str, key: str = "") -> OpenModel:
    """Without a `key`, LangChain takes the one from the environment."""
    if provider not in PROVIDERS:
        raise ModelError(f"There is no provider called {provider}.")
    if not model or re.search(r"\s", model + key):
        raise ModelError("Write the model's name and the key without spaces.")
    if not key and not has_key(provider):
        raise ModelError(f"{PROVIDERS[provider].name} needs an API key.")
    options: dict[str, Any] = PROVIDERS[provider].options | ({"api_key": key} if key else {})
    # A busy provider often recovers within the half minute that these retries take.
    client = init_chat_model(model, model_provider=provider, max_retries=6, **options)
    return OpenModel(PROVIDERS[provider], model, client)


def has_key(provider: str) -> bool:
    """Whether a provider can be used. Local models always can."""
    name = PROVIDERS[provider].key_name
    return not name or bool(os.environ.get(name))


async def installed_models() -> list[str]:
    """The local models on this computer, or none when Ollama isn't running."""
    try:
        # It can be slow when it hasn't been used for a while.
        found = await ollama.AsyncClient(timeout=15).list()
    except Exception:
        return []
    return [item.model for item in found.models if item.model]
