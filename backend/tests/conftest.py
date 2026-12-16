from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from coach.config import Settings
from coach.context import AppContext, open_context
from coach.services import learners
from tests.fake_language import FakeEmbedder, write_pack
from tests.fake_models import FakeModels
from tests.fake_server import FakeServer, run_fake_server


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def server() -> Iterator[FakeServer]:
    with run_fake_server() as fake:
        yield fake


@pytest.fixture
def settings(tmp_path: Path, server: FakeServer) -> Settings:
    write_pack(tmp_path / "languages", server)
    return Settings(
        data_dir=tmp_path / "data",
        languages_dir=tmp_path / "languages",
        crossref_url=f"{server.url}/crossref/",
    )


@pytest.fixture
def models() -> FakeModels:
    return FakeModels()


@pytest.fixture
def empty_context(settings: Settings, models: FakeModels) -> Iterator[AppContext]:
    with open_context(settings, FakeEmbedder(), models) as context:
        yield context


@pytest.fixture
def context(empty_context: AppContext) -> AppContext:
    """Esperanto is installed. Ana (1) and Beto (2) are learning it."""
    empty_context.installer.install(empty_context.packs["eo"])
    with empty_context.sessions.begin() as session:
        learners.create_learner(session, "Ana", ["eo"], "A1")
        learners.create_learner(session, "Beto", ["eo"], "A1")
    return empty_context


@pytest.fixture
def session(context: AppContext) -> Iterator[Session]:
    with context.sessions() as session:
        yield session
