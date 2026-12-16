import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from coach.api.app import create_app
from coach.config import Settings
from coach.llm.secrets import MemorySecrets
from tests.fake_language import FakeEmbedder, write_pack
from tests.fake_server import FakeServer, Reply


@pytest.fixture
def client(tmp_path: Path, server: FakeServer) -> Iterator[TestClient]:
    write_pack(tmp_path / "languages", server)
    write_pack(tmp_path / "languages", server, code="ido")
    settings = Settings(
        data_dir=tmp_path / "data",
        languages_dir=tmp_path / "languages",
        crossref_url=f"{server.url}/crossref/",
    )
    app = create_app(settings, MemorySecrets(), FakeEmbedder())
    with TestClient(app, base_url="http://localhost") as client:
        yield client


def language(client: TestClient, code: str = "eo") -> dict:
    return next(item for item in client.get("/api/languages").json() if item["code"] == code)


def wait_until_finished(client: TestClient, code: str = "eo") -> dict:
    for _ in range(500):
        found = language(client, code)
        if found["installation"] and found["installation"]["state"] != "running":
            return found
        time.sleep(0.02)
    raise AssertionError("The installation never finished")


def test_choosing_a_language_downloads_nothing(client: TestClient, server: FakeServer):
    created = client.post("/api/learners", json={"name": " Ana ", "languages": ["eo", "ido"]})
    assert created.status_code == 201
    assert created.json()["name"] == "Ana"
    assert [row["language"] for row in created.json()["languages"]] == ["eo", "ido"]
    assert client.get("/api/learners").json() == [created.json()]

    offered = language(client)
    assert offered["installed"] is False
    assert {"frequency", "dictionary", "Research summaries"} <= {
        item["title"] for item in offered["downloads"]
    }
    assert server.requests == []


@pytest.mark.parametrize("body", [{}, {"agreed": False}])
def test_installing_needs_permission(client: TestClient, server: FakeServer, body: dict):
    assert client.post("/api/languages/eo/install", json=body).status_code == 422
    assert server.requests == []


def test_installing_then_searching(client: TestClient):
    question = {"q": "plural noun", "language": "eo"}
    assert client.get("/api/knowledge/search", params=question).status_code == 409

    started = client.post("/api/languages/eo/install", json={"agreed": True})
    assert started.status_code == 202
    done = wait_until_finished(client)
    assert (done["installed"], done["installation"]["state"]) == (True, "done")

    [first, *_] = client.get("/api/knowledge/search", params=question).json()
    assert (first["collection"], first["key"], first["language"]) == ("grammar", "plural", "eo")
    techniques = client.get("/api/techniques").json()
    assert len(techniques) == 10
    assert techniques[0]["sources"][0]["url"].startswith("https://doi.org/")


def test_research_is_cited_with_its_source(client: TestClient):
    client.post("/api/languages/eo/install", json={"agreed": True})
    wait_until_finished(client)
    params = {"q": "corrective feedback", "collection": ["techniques", "research"]}
    for passage in client.get("/api/knowledge/search", params=params).json():
        assert passage["sources"], passage["key"]


def test_a_failed_installation_explains_itself_and_can_be_retried(
    client: TestClient, server: FakeServer
):
    good = server.routes["/sentences"]
    server.on("/sentences", Reply("gone", 500))
    client.post("/api/languages/eo/install", json={"agreed": True})
    failed = wait_until_finished(client)
    assert failed["installed"] is False
    assert "Couldn't download from" in failed["installation"]["step"]

    server.on("/sentences", *good)
    client.post("/api/languages/eo/install", json={"agreed": True})
    assert wait_until_finished(client)["installed"] is True


def test_languages_the_app_does_not_offer(client: TestClient):
    assert client.post("/api/languages/xx/install", json={"agreed": True}).status_code == 404
    new = {"name": "Ana", "languages": ["xx"]}
    assert client.post("/api/learners", json=new).status_code == 404
    assert client.get("/api/learners").json() == []


def test_adding_a_language_later(client: TestClient):
    learner = client.post("/api/learners", json={"name": "Ana", "languages": ["eo"]}).json()
    url = f"/api/learners/{learner['id']}/languages"
    updated = client.post(url, json={"language": "ido"}).json()
    assert [row["language"] for row in updated["languages"]] == ["eo", "ido"]
    assert client.post("/api/learners/99/languages", json={"language": "ido"}).status_code == 404
