"""The REST API that the web page uses, with a fake model."""

import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from coach.api.app import create_app
from coach.config import Settings
from coach.exercises import word_review
from tests.fakes.language import FakeEmbedder
from tests.fakes.models import DRAFT, LOOKUPS, PLAN, FakeModels
from tests.waiting import wait_for


@pytest.fixture
def client(settings: Settings, models: FakeModels) -> Iterator[TestClient]:
    with TestClient(create_app(settings, FakeEmbedder(), models)) as client:
        yield client


@pytest.fixture
def ready(installed_data: Path, settings: Settings) -> Iterator[TestClient]:
    """Esperanto is installed. Ana (1) and Beto (2) are learning it."""
    shutil.copytree(installed_data, settings.data_dir)
    with TestClient(create_app(settings, FakeEmbedder(), FakeModels())) as client:
        yield client


def installed(client: TestClient) -> Any:
    """The languages, once the first one is installed."""
    return wait_for(lambda: client.get("/api/languages").json(), lambda data: data[0]["installed"])


def test_from_the_first_visit_to_a_graded_exercise(client: TestClient, models: FakeModels):
    assert client.get("/api/learners").json() == []
    new = {"name": "Ana", "languages": ["eo"], "level": "A1"}
    assert client.post("/api/learners", json=new).json()["id"] == 1

    [language] = client.get("/api/languages").json()
    assert not language["installed"] and language["downloads"][0]["licence"] == "CC0"
    assert client.post("/api/languages/eo/install", json={}).status_code == 422, "no permission"
    assert client.post("/api/languages/eo/install", json={"agreed": True}).status_code == 202
    [language] = installed(client)
    again = client.post("/api/languages/eo/install", json={"agreed": True})
    assert again.status_code == 409, "it must not be added twice"

    wanted = {"language": "eo", "type": "grammar_practice"}
    failed = client.post("/api/learners/1/exercises", json=wanted)
    assert (failed.status_code, failed.json()["detail"]) == (409, "There is no model.")
    models.replies = [PLAN, LOOKUPS, DRAFT]
    exercise = client.post("/api/learners/1/exercises", json=wanted).json()
    assert exercise["tasks"][0].keys() == {"prompt", "hint"}, "the answers stay on the server"
    assert exercise["steps"][0]["agent"] == "learning"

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


def test_the_name_can_be_changed(ready: TestClient):
    assert ready.put("/api/learners/1", json={"name": "Anna"}).json()["name"] == "Anna"
    assert [person["name"] for person in ready.get("/api/learners").json()] == ["Anna", "Beto"]
    assert ready.put("/api/learners/1", json={"name": ""}).status_code == 422
    assert ready.put("/api/learners/9", json={"name": "Anna"}).status_code == 404


def test_the_length_of_a_word_review(ready: TestClient, monkeypatch: pytest.MonkeyPatch):
    asked = []
    original = word_review.make

    def spy(session, learner_id, language, words):
        asked.append(words)
        return original(session, learner_id, language, words)

    monkeypatch.setattr(word_review, "make", spy)
    wanted = {"language": "eo", "type": "word_review"}
    ready.post("/api/learners/1/exercises", json=wanted)
    ready.post("/api/learners/1/exercises", json=wanted | {"words": 15})
    assert asked == [5, 15]
    assert ready.post("/api/learners/1/exercises", json=wanted | {"words": 7}).status_code == 422


def test_asking_and_changing_the_level(client: TestClient):
    client.post("/api/learners", json={"name": "Ana", "languages": ["eo"], "level": "A1"})
    learner = client.put("/api/learners/1/languages/eo", json={"level": "B1"}).json()
    assert learner["languages"] == [{"language": "eo", "level": "B1"}]
    assert client.put("/api/learners/1/languages/xx", json={"level": "B1"}).status_code == 404

    client.post("/api/languages/eo/install", json={"agreed": True})
    installed(client)
    assert client.get("/api/learners/1/languages/eo/progress").json()["average_score"] is None
    question = {"question": "material at gradually separated time intervals", "language": "eo"}
    result = client.post("/api/learners/1/questions", json=question).json()
    assert result["answer"] == "", "there is no model in this test"
    [first, *_] = result["passages"]
    assert first["key"] == "spaced-repetition"
    assert first["sources"][0]["url"].startswith("https://doi.org/")


def test_every_exercise_comes_with_its_evidence(ready: TestClient):
    types = ready.get("/api/exercise-types").json()
    assert [item["key"] for item in types] == ["word_review", "grammar_practice", "reading"]
    for item in types:
        assert item["evidence"] and item["source"]["url"].startswith("https://doi.org/")
        assert len(item["techniques"]) == 3
        assert all(technique["sources"] for technique in item["techniques"])


def test_an_exercise_belongs_to_one_learner(ready: TestClient):
    wanted = {"language": "eo", "type": "word_review"}
    exercise = ready.post("/api/learners/1/exercises", json=wanted).json()
    answers = {"answers": ["" for _ in exercise["tasks"]]}
    path = f"exercises/{exercise['id']}/answers"
    assert ready.post(f"/api/learners/2/{path}", json=answers).status_code == 404
    assert ready.post(f"/api/learners/1/{path}", json=answers).status_code == 200


@pytest.mark.parametrize("type", ["word_review", "grammar_practice", "reading"])
def test_exercises_need_the_downloaded_materials(client: TestClient, type: str):
    client.post("/api/learners", json=NEW_LEARNER)
    reply = client.post("/api/learners/1/exercises", json={"language": "eo", "type": type})
    assert reply.status_code == 409
    assert reply.json()["detail"] == "Download the materials for this language first."


def test_spaces_and_repeats_are_ignored(client: TestClient):
    new = {"name": " Carla ", "languages": ["eo", "eo"], "level": "A1"}
    learner = client.post("/api/learners", json=new).json()
    assert learner["name"] == "Carla"
    assert learner["languages"] == [{"language": "eo", "level": "A1"}]


EXERCISE = {"language": "eo", "type": "reading"}
NEW_LEARNER = {"name": "Carla", "languages": ["eo"], "level": "A1"}


@pytest.mark.parametrize(
    ("path", "body", "explanation"),
    [
        ("learners/1/exercises", EXERCISE | {"type": "karaoke"}, "no exercise type called karaoke"),
        ("learners/1/exercises", EXERCISE | {"language": "xx"}, "Use one of: eo"),
        ("learners/9/exercises", EXERCISE, "no learner with ID 9"),
        ("learners/1/exercises/9/answers", {"answers": []}, "no exercise with ID 9"),
        ("learners/1/questions", {"language": "xx", "question": "Why?"}, "Use one of: eo"),
        ("learners", NEW_LEARNER | {"languages": ["xx"]}, "language with the code xx"),
        ("languages/xx/install", {"agreed": True}, "language with the code xx"),
    ],
)
def test_what_does_not_exist_is_explained(
    ready: TestClient, path: str, body: dict[str, Any], explanation: str
):
    reply = ready.post(f"/api/{path}", json=body)
    assert reply.status_code == 404
    assert explanation in reply.json()["detail"]


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("learners", NEW_LEARNER | {"name": "  "}),
        ("learners", NEW_LEARNER | {"languages": []}),
        ("learners", NEW_LEARNER | {"level": "Z9"}),
        ("learners/1/questions", {"language": "eo", "question": ""}),
        ("learners/1/questions", {"language": "eo", "question": "a" * 501}),
        ("languages/eo/install", {"agreed": False}),
    ],
)
def test_input_that_makes_no_sense_is_rejected(ready: TestClient, path: str, body: dict[str, Any]):
    assert ready.post(f"/api/{path}", json=body).status_code == 422
