"""FastAPI application factory."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

from coach import __version__
from coach.api import models
from coach.config import Settings, get_settings
from coach.context import open_context
from coach.llm.base import ErrorKind, LLMError
from coach.llm.secrets import KeyringSecrets, SecretStore
from coach.services.errors import NotFoundError

# Rejecting other Host headers stops a web page from reaching this unauthenticated
# local API through DNS rebinding.
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]

# Everything else means the provider let us down, which is a 502.
LLM_ERROR_STATUS = {
    ErrorKind.NOT_CONFIGURED: 409,
    ErrorKind.BLOCKED_LOCAL_ONLY: 409,
    ErrorKind.BAD_REQUEST: 400,
    ErrorKind.MODEL_NOT_FOUND: 404,
}


class Health(BaseModel):
    status: Literal["ok"]
    version: str


def create_app(settings: Settings | None = None, secrets: SecretStore | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with open_context(settings or get_settings(), secrets or KeyringSecrets()) as context:
            app.state.context = context
            yield

    app = FastAPI(title="Language Coach", version=__version__, lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=ALLOWED_HOSTS)
    app.include_router(models.router, prefix="/api")

    @app.exception_handler(LLMError)
    async def llm_error(_request: Request, error: LLMError) -> JSONResponse:
        status = LLM_ERROR_STATUS.get(error.kind, 502)
        return JSONResponse({"detail": str(error), "kind": error.kind}, status)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request: Request, error: RequestValidationError) -> JSONResponse:
        # FastAPI's own version repeats the rejected input, which may be an API key.
        detail = [{key: item[key] for key in ("type", "loc", "msg")} for item in error.errors()]
        return JSONResponse({"detail": detail}, 422)

    @app.exception_handler(NotFoundError)
    async def not_found(_request: Request, error: NotFoundError) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, 404)

    @app.get("/api/health")
    async def health() -> Health:
        return Health(status="ok", version=__version__)

    return app
