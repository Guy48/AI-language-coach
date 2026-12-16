"""What the API routes have in common."""

from typing import Annotated

from fastapi import Depends, Request

from coach.agents.runs import Runs
from coach.context import AppContext


def _get_context(request: Request) -> AppContext:
    return request.app.state.context


def _get_runs(request: Request) -> Runs:
    return request.app.state.runs


Context = Annotated[AppContext, Depends(_get_context)]
ExerciseRuns = Annotated[Runs, Depends(_get_runs)]
