"""The long-lived objects that the API, the agents and the MCP server share."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from coach.config import Settings
from coach.db.session import SessionFactory, open_database
from coach.languages.install import Installer
from coach.languages.pack import LanguagePack, load_packs
from coach.llm import Models
from coach.rag.embed import Embedder, LocalEmbedder
from coach.rag.index import create_search_tables
from coach.rag.techniques import Research, load_research
from coach.services import knowledge


@dataclass(frozen=True)
class AppContext:
    sessions: SessionFactory
    models: Models
    embedder: Embedder
    research: Research
    # Every language the app offers, whether or not it's installed.
    packs: dict[str, LanguagePack]
    installer: Installer


@contextmanager
def open_context(
    settings: Settings, embedder: Embedder | None = None, models: Models | None = None
) -> Iterator[AppContext]:
    """Tests pass their own embedder and models."""
    sessions = open_database(settings.data_dir / "coach.db")
    embedder = embedder or LocalEmbedder(settings.data_dir / "models")
    packs = load_packs(settings.languages_dir)
    research = load_research(settings.content_dir / "techniques.yaml")
    installer = Installer(sessions, embedder, research, settings.crossref_url)
    with sessions.begin() as session:
        create_search_tables(session, embedder)
        installed = knowledge.installed_languages(session)
    # Picks up grammar notes that were edited since the last start.
    for code in installed & packs.keys():
        installer.index_grammar(packs[code])
    try:
        yield AppContext(sessions, models or Models(settings), embedder, research, packs, installer)
    finally:
        sessions.kw["bind"].dispose()
