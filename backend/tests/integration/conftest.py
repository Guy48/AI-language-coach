"""The app with a real database, a tiny language and a fake model. Nothing uses the internet."""

import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from coach.config import Settings
from coach.context import AppContext, open_context
from coach.services import learners
from tests.fakes.language import FakeEmbedder, write_pack
from tests.fakes.models import FakeModels
from tests.fakes.server import FakeServer, run_fake_server


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def server() -> Iterator[FakeServer]:
    with run_fake_server() as fake:
        yield fake


def make_settings(folder: Path, server: FakeServer) -> Settings:
    write_pack(folder / "languages", server)
    return Settings(
        data_dir=folder / "data",
        languages_dir=folder / "languages",
        crossref_url=f"{server.url}/crossref/",
        env_file=folder / ".env",
    )


@pytest.fixture
def settings(tmp_path: Path, server: FakeServer) -> Settings:
    return make_settings(tmp_path, server)


@pytest.fixture
def models() -> FakeModels:
    return FakeModels()


@pytest.fixture
def empty_context(settings: Settings, models: FakeModels) -> Iterator[AppContext]:
    with open_context(settings, FakeEmbedder(), models) as context:
        yield context


@pytest.fixture(scope="session")
def installed_data(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Installing takes half a second, so it happens once and every test gets a copy."""
    folder = tmp_path_factory.mktemp("installed")
    with run_fake_server() as server:
        settings = make_settings(folder, server)
        with open_context(settings, FakeEmbedder(), FakeModels()) as context:
            context.installer.install(context.packs["eo"])
            with context.sessions.begin() as session:
                learners.create_learner(session, "Ana", ["eo"], "A1")
                learners.create_learner(session, "Beto", ["eo"], "A1")
    return settings.data_dir


@pytest.fixture
def context(installed_data: Path, settings: Settings, models: FakeModels) -> Iterator[AppContext]:
    """Esperanto is installed. Ana (1) and Beto (2) are learning it."""
    shutil.copytree(installed_data, settings.data_dir)
    with open_context(settings, FakeEmbedder(), models) as context:
        yield context


@pytest.fixture
def session(context: AppContext) -> Iterator[Session]:
    with context.sessions() as session:
        yield session
