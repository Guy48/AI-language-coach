"""The REST API that the web page uses."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from coach.agents.runs import Runs
from coach.api import exercises, knowledge, languages, learners
from coach.config import Settings
from coach.context import open_context
from coach.llm import Models
from coach.rag.embed import Embedder
from coach.services.errors import NotFoundError, NotReadyError


def create_app(
    settings: Settings | None = None,
    embedder: Embedder | None = None,
    models: Models | None = None,
) -> FastAPI:
    """Tests pass their own settings, embedder and models."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        with open_context(settings or Settings(), embedder, models) as context:
            app.state.context = context
            app.state.runs = Runs(context)
            yield

    app = FastAPI(title="Language Coach", lifespan=lifespan)
    for part in (learners, languages, knowledge, exercises):
        app.include_router(part.router, prefix="/api")

    @app.exception_handler(NotFoundError)
    async def not_found(_request: Request, error: NotFoundError) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, 404)

    @app.exception_handler(NotReadyError)
    async def not_ready(_request: Request, error: NotReadyError) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, 409)

    return app
