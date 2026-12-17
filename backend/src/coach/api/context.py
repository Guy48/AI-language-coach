"""What the API routes have in common."""

from typing import Annotated

from fastapi import Depends, Request

from coach.context import AppContext


def _get_context(request: Request) -> AppContext:
    return request.app.state.context


Context = Annotated[AppContext, Depends(_get_context)]
