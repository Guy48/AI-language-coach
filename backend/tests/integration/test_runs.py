"""Exercises that are made in the background."""

import asyncio
from dataclasses import replace

import anyio
import pytest
from sqlalchemy import delete

from coach.agents.runs import Run, Runs, RunState
from coach.context import AppContext
from coach.db.models import SentenceWord
from coach.services import practice
from tests.fakes.models import FakeModels

pytestmark = pytest.mark.anyio

ANA = 1


async def finish(run: Run) -> None:
    with anyio.fail_after(10):
        while run.state == RunState.RUNNING:  # noqa: ASYNC110 (the app has no event for this)
            await anyio.sleep(0.01)


class SilentModels(FakeModels):
    """Never answers, so a run goes on until it is cancelled."""

    def __init__(self):
        super().__init__()
        self.asked, self.cancelled = asyncio.Event(), asyncio.Event()

    async def write(self, role, output_type, messages):
        self.asked.set()
        try:
            await asyncio.Event().wait()
        finally:
            self.cancelled.set()


class BrokenModels(FakeModels):
    async def write(self, role, output_type, messages):
        raise KeyError("a bug, with details that aren't for the learner")


async def test_a_new_exercise_replaces_the_one_that_was_left(context: AppContext):
    models = SilentModels()
    runs = Runs(replace(context, models=models))
    left = runs.start(ANA, "eo", "grammar_practice")
    with anyio.fail_after(10):
        await models.asked.wait()

    new = runs.start(ANA, "eo", "word_review")  # needs no model
    assert runs.latest[ANA] is new
    await finish(new)
    with anyio.fail_after(10):
        await models.cancelled.wait()
    assert (new.state, left.exercise_id) == (RunState.DONE, None)
    with context.sessions() as session:
        assert [row.id for row in practice.history(session, ANA, "eo")] == [new.exercise_id]


async def test_a_known_problem_is_explained(context: AppContext):
    with context.sessions.begin() as session:
        session.execute(delete(SentenceWord))
    run = Runs(context).start(ANA, "eo", "word_review")
    await finish(run)
    assert (run.state, run.error) == (RunState.FAILED, "There are no words to review yet.")


async def test_a_bug_is_logged_and_its_details_stay_hidden(
    context: AppContext, caplog: pytest.LogCaptureFixture
):
    run = Runs(replace(context, models=BrokenModels())).start(ANA, "eo", "reading")
    await finish(run)
    assert (run.state, run.error) == (RunState.FAILED, "Something went wrong. Try again.")
    assert "a bug, with details" in caplog.text
