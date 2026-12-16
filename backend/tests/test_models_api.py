from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from coach.api.app import create_app
from coach.config import Settings
from coach.llm.secrets import MemorySecrets
from tests.fake_server import FakeServer, Reply

INSTALLED = {"name": "small:4b", "size": 3_000_000_000, "capabilities": ["completion"]}
CLOUD = {"name": "big:cloud", "size": 317, "remote_host": "https://ollama.com"}


@pytest.fixture
def secrets() -> MemorySecrets:
    return MemorySecrets()


@pytest.fixture
def client(tmp_path: Path, server: FakeServer, secrets: MemorySecrets) -> Iterator[TestClient]:
    settings = Settings(data_dir=tmp_path, ollama_url=server.url)
    with TestClient(create_app(settings, secrets), base_url="http://localhost") as client:
        yield client


def key_sources(client: TestClient) -> dict[str, str]:
    return {p["id"]: p["key"] for p in client.get("/api/providers").json()}


def test_saving_a_key_never_shows_it_again(client: TestClient, secrets: MemorySecrets):
    assert key_sources(client)["anthropic"] == "missing"
    response = client.put("/api/providers/anthropic/key", json={"key": " sk-secret \n"})
    assert response.status_code == 204
    assert secrets.get("anthropic") == "sk-secret"
    assert key_sources(client)["anthropic"] == "stored"
    assert "sk-secret" not in client.get("/api/providers").text

    assert client.delete("/api/providers/anthropic/key").status_code == 204
    assert key_sources(client)["anthropic"] == "missing"


def test_environment_keys_win(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    client.put("/api/providers/openai/key", json={"key": "stored"})
    monkeypatch.setenv("OPENAI_API_KEY", "from-env")
    assert key_sources(client)["openai"] == "environment"


def test_a_rejected_key_is_not_echoed(client: TestClient):
    response = client.put("/api/providers/anthropic/key", json={"key": ["sk-secret"]})
    assert response.status_code == 422
    assert "sk-secret" not in response.text


def test_local_providers_take_no_key(client: TestClient):
    assert client.put("/api/providers/ollama/key", json={"key": "x"}).status_code == 400


def test_agent_settings_round_trip_and_report_problems(client: TestClient):
    settings = client.get("/api/settings/models").json()
    assert settings["local_only"] is False
    assert settings["agents"]["generation"] == {
        "provider": "anthropic",
        "model": "claude-opus-5-5",
        "effort": "medium",
        "problem": "needs_key",
    }

    local = {"provider": "ollama", "model": "small:4b", "effort": None}
    client.put("/api/settings/models/agents/generation", json=local)
    settings = client.put("/api/settings/models/local-only", json={"enabled": True}).json()
    assert settings["agents"]["generation"] == local | {"problem": None}
    assert settings["agents"]["evaluation"]["problem"] == "blocked_by_local_only"


def test_unknown_providers_and_agents_are_rejected(client: TestClient):
    url = "/api/settings/models/agents"
    assert client.put(f"{url}/generation", json={"provider": "x", "model": "m"}).status_code == 409
    assert client.put(f"{url}/x", json={"provider": "ollama", "model": "m"}).status_code == 422


def test_model_list_shows_what_really_runs_here(client: TestClient, server: FakeServer):
    server.on("/api/tags", Reply({"models": [INSTALLED, CLOUD]}))
    assert client.get("/api/providers/ollama/models").json() == [
        {"name": "big:cloud", "local": False},
        {"name": "small:4b", "local": True},
    ]


def test_model_check(client: TestClient, server: FakeServer):
    card = '{"spanish": "casa", "gender": "feminine", "example": "La casa es grande."}'
    server.on("/api/tags", Reply({"models": [INSTALLED]}))
    server.on(
        "/api/chat",
        Reply({"model": "small:4b", "message": {"content": card}, "done_reason": "stop"}),
    )
    response = client.post("/api/models/check", json={"provider": "ollama", "model": "small:4b"})
    assert response.status_code == 200
    assert response.json()["card"]["spanish"] == "casa"


def test_failures_explain_themselves(client: TestClient):
    response = client.post(
        "/api/models/check", json={"provider": "anthropic", "model": "claude-opus-5-5"}
    )
    assert response.status_code == 409
    assert response.json() == {
        "detail": "Add an API key for Anthropic first.",
        "kind": "not_configured",
    }


def test_another_website_cannot_spend_money_here(client: TestClient):
    """Browsers let any page send text/plain without asking, so it must not count as JSON."""
    response = client.post(
        "/api/models/check",
        content='{"provider": "anthropic", "model": "claude-opus-5-5"}',
        headers={"content-type": "text/plain", "origin": "https://evil.example"},
    )
    assert response.status_code == 422
