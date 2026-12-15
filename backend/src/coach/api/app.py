"""FastAPI application factory."""

from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

from coach import __version__

# Rejecting other Host headers stops a web page from reaching this unauthenticated
# local API through DNS rebinding.
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]


class Health(BaseModel):
    status: Literal["ok"]
    version: str


def create_app() -> FastAPI:
    app = FastAPI(title="Language Coach", version=__version__)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=ALLOWED_HOSTS)

    @app.get("/api/health")
    async def health() -> Health:
        return Health(status="ok", version=__version__)

    return app
