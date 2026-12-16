"""The whole path that the web page uses, without a model."""

import time
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from coach.api.app import create_app
from coach.config import Settings
from tests.fake_language import FakeEmbedder
from tests.fake_models import FakeModels


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings, FakeEmbedder(), FakeModels())) as client:
        yield client


def wait_for(client: TestClient, path: str, done: Any) -> Any:
    for _ in range(200):
        data = client.get(path).json()
        if done(data):
            return data
        time.sleep(0.05)
    raise AssertionError(f"{path} never finished")


def test_from_the_first_visit_to_a_graded_exercise(client: TestClient):
    assert client.get("/api/learners").json() == []
    new = {"name": "Ana", "languages": ["eo"], "level": "A1"}
    assert client.post("/api/learners", json=new).json()["id"] == 1

    [language] = client.get("/api/languages").json()
    assert not language["installed"] and language["downloads"][0]["licence"] == "CC0"
    assert client.post("/api/languages/eo/install", json={}).status_code == 422, "no permission"
    assert client.post("/api/languages/eo/install", json={"agreed": True}).status_code == 202
    [language] = wait_for(client, "/api/languages", lambda data: data[0]["installed"])
    again = client.post("/api/languages/eo/install", json={"agreed": True})
    assert again.status_code == 409, "it must not be added twice"

    start = {"language": "eo", "type": "grammar_practice"}
    assert client.post("/api/learners/1/exercises", json=start).status_code == 202
    run = wait_for(client, "/api/learners/1/run", lambda data: data["state"] != "running")
    exercise = run["exercise"]
    assert "answers" not in str(exercise), "the answers stay on the server"

    path = f"/api/learners/1/exercises/{exercise['id']}/answers"
    assert client.post(path, json={"answers": ["one"]}).status_code == 422
    result = client.post(path, json={"answers": ["Kato estas granda", "", ""]}).json()
    assert [verdict["correct"] for verdict in result["verdicts"]] == [True, False, False]
    assert result["steps"][-1]["summary"] == "coach_record_result"

    progress = client.get("/api/learners/1/languages/eo/progress").json()
    assert (progress["exercises"], progress["average_score"]) == (1, pytest.approx(1 / 3))
    assert [day["exercises"] for day in progress["week"]] == [0, 0, 0, 0, 0, 0, 1]
    assert progress["grammar"][0]["title"] == "Plural nouns"
    assert client.post(path, json={"answers": ["", "", ""]}).status_code == 409


def test_asking_and_changing_the_level(client: TestClient):
    client.post("/api/learners", json={"name": "Ana", "languages": ["eo"], "level": "A1"})
    learner = client.put("/api/learners/1/languages/eo", json={"level": "B1"}).json()
    assert learner["languages"] == [{"language": "eo", "level": "B1"}]
    assert client.put("/api/learners/1/languages/xx", json={"level": "B1"}).status_code == 404

    client.post("/api/languages/eo/install", json={"agreed": True})
    wait_for(client, "/api/languages", lambda data: data[0]["installed"])
    assert client.get("/api/learners/1/languages/eo/progress").json()["average_score"] is None
    question = {"question": "material at gradually separated time intervals", "language": "eo"}
    result = client.post("/api/learners/1/questions", json=question).json()
    assert result["answer"] == "", "there is no model in this test"
    [first, *_] = result["passages"]
    assert first["key"] == "spaced-repetition"
    assert first["sources"][0]["url"].startswith("https://doi.org/")
