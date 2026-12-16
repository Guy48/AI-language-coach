from io import BytesIO, TextIOWrapper

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from coach import __version__
from coach.api.app import create_app
from coach.cli import allow_any_text, main
from coach.config import REPO_DIR, Settings


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app(), base_url="http://localhost")


def test_health_reports_version(client: TestClient):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__}


def test_unknown_host_is_rejected(client: TestClient):
    response = client.get("/api/health", headers={"host": "evil.example"})
    assert response.status_code == 400


def test_server_listens_on_this_machine_only_by_default(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("COACH_HOST", raising=False)
    assert Settings(_env_file=None).host == "127.0.0.1"  # pyright: ignore[reportCallIssue]


def test_repo_dir_points_at_the_project_root():
    assert (REPO_DIR / "language-learning-techniques.md").is_file()


def test_cli_version():
    result = CliRunner().invoke(main, ["version"])
    assert result.exit_code == 0
    assert result.output.strip() == __version__


def test_output_never_crashes_on_a_character_windows_cannot_print(
    monkeypatch: pytest.MonkeyPatch,
):
    piped = TextIOWrapper(BytesIO(), encoding="cp1252")
    monkeypatch.setattr("sys.stdout", piped)
    allow_any_text()
    print("✓ señor", file=piped, flush=True)
    assert piped.buffer.getvalue().startswith(b"? se\xf1or")  # pyright: ignore[reportAttributeAccessIssue]
