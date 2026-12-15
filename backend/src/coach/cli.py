"""Command line entry point: `uv run coach <command>`."""

import json
from typing import Annotated

import typer
import uvicorn

from coach import __version__
from coach.api.app import create_app
from coach.config import get_settings

main = typer.Typer(no_args_is_help=True, help="AI language coach.")


@main.callback()
def root() -> None:
    """Keeps subcommands explicit even while there is only one."""


@main.command()
def version() -> None:
    """Print the installed version."""
    typer.echo(__version__)


@main.command()
def openapi() -> None:
    """Print the API schema that the frontend types are generated from."""
    typer.echo(json.dumps(create_app().openapi(), indent=2))


@main.command()
def serve(
    reload: Annotated[bool, typer.Option(help="Restart when the code changes.")] = False,
) -> None:
    """Run the API server on this machine."""
    settings = get_settings()
    uvicorn.run(
        "coach.api.app:create_app",
        factory=True,
        host=settings.host,
        port=settings.port,
        reload=reload,
    )
