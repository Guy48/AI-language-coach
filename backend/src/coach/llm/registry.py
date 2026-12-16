"""Every provider the app knows, and how to connect to each one."""

import os
from dataclasses import dataclass
from enum import StrEnum

from coach.config import Settings
from coach.llm.adapters.anthropic import AnthropicProvider
from coach.llm.adapters.gemini import GeminiProvider
from coach.llm.adapters.ollama import OllamaProvider
from coach.llm.adapters.openai_compatible import OpenAICompatibleProvider
from coach.llm.base import ErrorKind, LLMError, LLMProvider
from coach.llm.secrets import SecretStore


@dataclass(frozen=True)
class ProviderInfo:
    id: str
    label: str
    # The environment variable for the key. Providers without one need no key.
    key_env: str | None = None
    # What we suggest. Gemini's is free on Google's free tier. Ollama's is small enough for an
    # older laptop, but grades Spanish poorly (see evals/reports/local-models.md).
    default_model: str | None = None

    @property
    def cloud(self) -> bool:
        return self.key_env is not None


PROVIDERS = {
    info.id: info
    for info in (
        ProviderInfo("anthropic", "Anthropic", "ANTHROPIC_API_KEY", "claude-opus-5-5"),
        ProviderInfo("openai", "OpenAI", "OPENAI_API_KEY"),
        ProviderInfo("gemini", "Google Gemini", "GEMINI_API_KEY", "gemini-3.5-flash-lite"),
        ProviderInfo("ollama", "Ollama", default_model="qwen3.5:2b"),
        ProviderInfo("lmstudio", "LM Studio"),
    )
}


class KeySource(StrEnum):
    ENVIRONMENT = "environment"
    STORED = "stored"
    SIGN_IN = "sign_in"
    NOT_NEEDED = "not_needed"
    MISSING = "missing"


class ProviderRegistry:
    def __init__(self, settings: Settings, secrets: SecretStore):
        self._settings = settings
        self._secrets = secrets
        self._open: dict[str, LLMProvider] = {}

    def info(self, provider_id: str) -> ProviderInfo:
        if provider_id not in PROVIDERS:
            raise LLMError(ErrorKind.NOT_CONFIGURED, f"There is no provider called {provider_id}.")
        return PROVIDERS[provider_id]

    def key_source(self, provider_id: str) -> KeySource:
        info = self.info(provider_id)
        if info.key_env is None:
            return KeySource.NOT_NEEDED
        if os.environ.get(info.key_env):
            return KeySource.ENVIRONMENT
        if self._secrets.get(info.id):
            return KeySource.STORED
        if info.id == "anthropic" and AnthropicProvider.is_signed_in():
            return KeySource.SIGN_IN
        return KeySource.MISSING

    def set_key(self, provider_id: str, key: str) -> None:
        if not self.info(provider_id).cloud:
            raise LLMError(ErrorKind.BAD_REQUEST, f"{self.info(provider_id).label} needs no key.")
        self._secrets.set(provider_id, key)
        # Not closed here, because a request may still be using the old connection.
        self._open.pop(provider_id, None)

    def delete_key(self, provider_id: str) -> None:
        self._secrets.delete(self.info(provider_id).id)
        self._open.pop(provider_id, None)

    def get(self, provider_id: str) -> LLMProvider:
        if provider_id not in self._open:
            self._open[provider_id] = self._connect(provider_id)
        return self._open[provider_id]

    def _connect(self, provider_id: str) -> LLMProvider:
        info = self.info(provider_id)
        key = self._secrets.get(info.id) if info.cloud else None
        if info.key_env:
            key = os.environ.get(info.key_env) or key
        if self.key_source(provider_id) is KeySource.MISSING:
            raise LLMError(ErrorKind.NOT_CONFIGURED, f"Add an API key for {info.label} first.")
        match provider_id:
            case "anthropic":
                return AnthropicProvider(key)
            case "openai":
                return OpenAICompatibleProvider(info.id, info.label, key or "")
            case "gemini":
                return GeminiProvider(key or "")
            case "lmstudio":
                # LM Studio ignores the key, but the SDK insists on one.
                return OpenAICompatibleProvider(
                    info.id, info.label, "not-needed", self._settings.lmstudio_url
                )
            case _:
                return OllamaProvider(
                    self._settings.ollama_url, self._settings.ollama_context_tokens
                )

    async def close(self) -> None:
        for provider in self._open.values():
            await provider.close()
        self._open.clear()
