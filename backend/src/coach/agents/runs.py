"""Making exercises in the background, so the page can follow along."""

import asyncio
import logging
from dataclasses import dataclass, field
from enum import StrEnum
from uuid import uuid4

from coach.agents.make import make_exercise
from coach.agents.trace import Trace
from coach.context import AppContext
from coach.services.errors import NotFoundError, NotReadyError

logger = logging.getLogger(__name__)


class RunState(StrEnum):
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


@dataclass
class Run:
    learner_id: int
    id: str = field(default_factory=lambda: uuid4().hex)
    trace: Trace = field(default_factory=Trace)
    state: RunState = RunState.RUNNING
    exercise_id: int | None = None
    # Set when the run failed. Safe to show.
    error: str | None = None


class Runs:
    """Keeps the latest run of each learner."""

    def __init__(self, app: AppContext):
        self._app = app
        self._runs: dict[int, Run] = {}
        self._tasks: set[asyncio.Task[None]] = set()

    def start(self, learner_id: int, language: str, exercise_key: str) -> Run:
        """Start making an exercise. A second request while one is running joins the first."""
        current = self._runs.get(learner_id)
        if current and current.state is RunState.RUNNING:
            return current
        run = self._runs[learner_id] = Run(learner_id)
        task = asyncio.create_task(self._make(run, language, exercise_key))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return run

    def get(self, learner_id: int, run_id: str) -> Run:
        run = self._runs.get(learner_id)
        if run is None or run.id != run_id:
            raise NotFoundError("That exercise is no longer being made. Start a new one.")
        return run

    async def close(self) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    async def _make(self, run: Run, language: str, exercise_key: str) -> None:
        try:
            run.exercise_id = await make_exercise(
                self._app, run.trace, run.learner_id, language, exercise_key
            )
            run.state = RunState.DONE
        except NotReadyError as error:
            run.state, run.error = RunState.FAILED, str(error)
        except Exception:
            logger.exception("Making an exercise failed")
            run.state = RunState.FAILED
            run.error = "Something went wrong while making the exercise. Try again."
