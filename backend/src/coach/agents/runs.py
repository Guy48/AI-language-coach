"""Making exercises in the background, so the page can follow along."""

import asyncio
import logging
from dataclasses import dataclass, field
from enum import StrEnum

from coach.agents.make import make_exercise
from coach.agents.trace import Trace
from coach.context import AppContext
from coach.services.errors import NotReadyError

logger = logging.getLogger(__name__)


class RunState(StrEnum):
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


@dataclass
class Run:
    trace: Trace = field(default_factory=Trace)
    state: RunState = RunState.RUNNING
    exercise_id: int | None = None
    # Why it failed, in words for the learner.
    error: str = ""


class Runs:
    """Keeps the latest run of each learner."""

    def __init__(self, app: AppContext):
        self._app = app
        self._tasks: dict[int, asyncio.Task[None]] = {}
        self.latest: dict[int, Run] = {}

    def start(self, learner_id: int, language: str, exercise_key: str) -> Run:
        if unfinished := self._tasks.get(learner_id):
            unfinished.cancel()  # the learner left that exercise
        run = self.latest[learner_id] = Run()
        self._tasks[learner_id] = asyncio.create_task(
            self._make(run, learner_id, language, exercise_key)
        )
        return run

    async def _make(self, run: Run, learner_id: int, language: str, exercise_key: str) -> None:
        try:
            run.exercise_id = await make_exercise(
                self._app, run.trace, learner_id, language, exercise_key
            )
            run.state = RunState.DONE
        except NotReadyError as error:
            run.state, run.error = RunState.FAILED, str(error)
        except Exception:
            logger.exception("Making an exercise failed")
            run.state, run.error = RunState.FAILED, "Something went wrong. Try again."
