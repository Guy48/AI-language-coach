import json
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from coach.api.app import create_app
from coach.config import Settings
from coach.languages.install import install
from coach.llm.secrets import MemorySecrets
from tests.fake_language import FakeEmbedder, write_pack
from tests.fake_server import FakeServer


@pytest.fixture
def client(tmp_path: Path, server: FakeServer) -> Iterator[TestClient]:
    """Ana learns Esperanto, which is installed. No language model is set up."""
    write_pack(tmp_path / "languages", server)
    write_pack(tmp_path / "languages", server, code="ido")
    settings = Settings(
        data_dir=tmp_path / "data",
        languages_dir=tmp_path / "languages",
        crossref_url=f"{server.url}/crossref/",
    )
    app = create_app(settings, MemorySecrets(), FakeEmbedder())
    with TestClient(app, base_url="http://localhost") as client:
        context = app.state.context
        install(context.installation, context.packs["eo"], lambda *_: None)
        client.post("/api/learners", json={"name": "Ana", "languages": ["eo", "ido"]})
        yield client


def make(client: TestClient, kind: str) -> dict[str, Any]:
    body = {"language": "eo", "type": kind}
    run = client.post("/api/learners/1/exercises", json=body).json()
    for _ in range(500):
        if run["state"] != "running":
            return run
        time.sleep(0.02)
        run = client.get(f"/api/learners/1/runs/{run['id']}").json()
    raise AssertionError("The exercise was never finished")


def test_the_catalog_explains_each_exercise(client: TestClient):
    types = {item["key"]: item for item in client.get("/api/exercise-types").json()}
    assert set(types) == {"word_review", "grammar_practice"}
    assert types["grammar_practice"]["uses_agents"] is True
    for item in types.values():
        assert len(item["techniques"]) >= 2
        assert all(technique["sources"] for technique in item["techniques"])


def test_a_word_review_from_start_to_finish(client: TestClient):
    run = make(client, "word_review")
    assert run["state"] == "done"
    exercise = run["exercise"]
    assert {"prompt", "hint"} == set(exercise["tasks"][0])

    url = f"/api/learners/1/exercises/{exercise['id']}/answers"
    answers = ["estas"] * len(exercise["tasks"])
    result = client.post(url, json={"answers": answers}).json()
    correct = [verdict["correct"] for verdict in result["verdicts"]]
    assert correct.count(True) == 1
    assert "kato" in {verdict["expected"] for verdict in result["verdicts"]}
    assert [step["summary"] for step in result["steps"]][-1] == "coach_record_result"
    assert client.post(url, json={"answers": answers}).status_code == 409


def test_answers_are_not_sent_before_the_learner_tries(client: TestClient):
    run = make(client, "grammar_practice")
    sent = json.dumps(run["exercise"]["tasks"])
    assert "A cat is big" in sent and "Kato estas granda" not in sent


def test_grammar_practice_works_without_a_model(client: TestClient):
    run = make(client, "grammar_practice")
    assert run["state"] == "done"
    assert {step["agent"] for step in run["steps"]} == {
        "learning",
        "retrieval",
        "generation",
        "code",
    }
    assert "Add an API key" in str(run["steps"])


def test_bad_requests(client: TestClient):
    url = "/api/learners/1/exercises"
    assert client.post(url, json={"language": "eo", "type": "juggling"}).status_code == 404
    assert client.post(url, json={"language": "fr", "type": "word_review"}).status_code == 404
    not_installed = client.post(url, json={"language": "ido", "type": "word_review"})
    assert not_installed.status_code == 409
    assert "Download" in not_installed.json()["detail"]
    assert client.get("/api/learners/1/runs/unknown").status_code == 404

    exercise = make(client, "word_review")["exercise"]
    answers = f"{url}/{exercise['id']}/answers"
    assert client.post(answers, json={"answers": ["one"]}).status_code == 422
    other = client.post("/api/learners", json={"name": "Beto", "languages": ["eo"]}).json()
    stolen = f"/api/learners/{other['id']}/exercises/{exercise['id']}/answers"
    assert client.post(stolen, json={"answers": ["a", "b", "c"]}).status_code == 404
