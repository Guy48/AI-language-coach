import socket
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from coach.config import Settings
from coach.context import AppContext, open_context
from coach.db.session import SessionFactory, open_database
from coach.languages.install import install
from coach.llm.secrets import MemorySecrets
from coach.services import learners
from tests.fake_language import FakeEmbedder, write_pack
from tests.fake_server import FakeServer, run_fake_server


@pytest.fixture
def session_factory(tmp_path: Path) -> Iterator[SessionFactory]:
    factory = open_database(tmp_path / "test.db")
    yield factory
    factory.kw["bind"].dispose()


@pytest.fixture
def session(session_factory: SessionFactory) -> Iterator[Session]:
    with session_factory() as session:
        yield session


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def server() -> Iterator[FakeServer]:
    with run_fake_server() as fake:
        yield fake


@pytest.fixture(autouse=True)
def no_real_credentials(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Keep the tests away from your real keys, whatever is set on this machine."""
    for name in (
        "ANTHROPIC_API_KEY",
        "ANTHROPIC_AUTH_TOKEN",
        "ANTHROPIC_PROFILE",
        "OPENAI_API_KEY",
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", str(tmp_path / "no-anthropic-config"))


@pytest.fixture(autouse=True)
def no_internet(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail any test that reaches beyond this machine, unless it's marked live."""
    if request.node.get_closest_marker("live"):
        return
    look_up = socket.getaddrinfo

    def local_only(host, *args, **kwargs):
        if host not in (None, "localhost", "127.0.0.1", "::1"):
            raise AssertionError(f"A test tried to reach {host}")
        return look_up(host, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", local_only)


@pytest.fixture
async def context(tmp_path: Path, server: FakeServer) -> AsyncIterator[AppContext]:
    """Esperanto and Ido are installed. Ana (1) learns Esperanto, and Beto (2) learns both."""
    for code in ("eo", "ido"):
        write_pack(tmp_path / "languages", server, code=code)
    settings = Settings(
        data_dir=tmp_path / "data",
        languages_dir=tmp_path / "languages",
        crossref_url=f"{server.url}/crossref/",
    )
    async with open_context(settings, MemorySecrets(), FakeEmbedder()) as context:
        for pack in context.packs.values():
            install(context.installation, pack, lambda *_: None)
        with context.sessions.begin() as session:
            learners.create_learner(session, "Ana", ["eo"])
            learners.create_learner(session, "Beto", ["eo", "ido"])
        yield context
