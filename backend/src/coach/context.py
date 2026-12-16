"""The app's long-lived objects, shared by the API server and the command line."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

from coach.config import Settings
from coach.db.session import SessionFactory, open_database
from coach.languages.install import InstallContext, Installer, refresh_grammar
from coach.languages.pack import LanguagePack, load_packs
from coach.llm.gateway import LLMGateway
from coach.llm.registry import ProviderRegistry
from coach.llm.secrets import SecretStore
from coach.rag.embed import Embedder, LocalEmbedder


@dataclass(frozen=True)
class AppContext:
    sessions: SessionFactory
    registry: ProviderRegistry
    gateway: LLMGateway
    embedder: Embedder
    # Every language the app offers, whether or not it is installed.
    packs: dict[str, LanguagePack]
    installation: InstallContext
    installer: Installer

    def describe(self, language: str) -> str:
        """A language's name and code, like "Spanish (es)"."""
        pack = self.packs.get(language)
        return f"{pack.manifest.name} ({language})" if pack else language


@asynccontextmanager
async def open_context(
    settings: Settings, secrets: SecretStore, embedder: Embedder | None = None
) -> AsyncIterator[AppContext]:
    sessions = open_database(settings.data_dir / "coach.db")
    registry = ProviderRegistry(settings, secrets)
    embedder = embedder or LocalEmbedder(settings.data_dir / "models")
    installation = InstallContext(settings, sessions, embedder)
    installer = Installer(installation)
    packs = load_packs(settings.languages_dir)
    refresh_grammar(installation, packs.values())
    try:
        yield AppContext(
            sessions,
            registry,
            LLMGateway(registry, sessions),
            embedder,
            packs,
            installation,
            installer,
        )
    finally:
        installer.close()
        await registry.close()
        sessions.kw["bind"].dispose()
