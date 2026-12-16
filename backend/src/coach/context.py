"""The app's long-lived objects, shared by the API server and the command line."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

from coach.config import Settings
from coach.db.session import SessionFactory, open_database
from coach.llm.gateway import LLMGateway
from coach.llm.registry import ProviderRegistry
from coach.llm.secrets import SecretStore


@dataclass(frozen=True)
class AppContext:
    sessions: SessionFactory
    registry: ProviderRegistry
    gateway: LLMGateway


@asynccontextmanager
async def open_context(settings: Settings, secrets: SecretStore) -> AsyncIterator[AppContext]:
    sessions = open_database(settings.data_dir / "coach.db")
    registry = ProviderRegistry(settings, secrets)
    try:
        yield AppContext(sessions, registry, LLMGateway(registry, sessions))
    finally:
        await registry.close()
        sessions.kw["bind"].dispose()
