"""Command line entry point: `uv run coach <command>`."""

import asyncio
import json
from datetime import date
from typing import Annotated

import typer
import uvicorn

from coach import __version__
from coach.api.app import create_app
from coach.config import get_settings
from coach.context import open_context
from coach.evaluation import local_models
from coach.llm.base import LLMError
from coach.llm.check import check_model
from coach.llm.registry import PROVIDERS, ProviderRegistry
from coach.llm.secrets import KeyringSecrets
from coach.services.model_settings import ModelChoice

main = typer.Typer(no_args_is_help=True, help="AI language coach.")
key_commands = typer.Typer(no_args_is_help=True, help="Manage API keys for cloud providers.")
main.add_typer(key_commands, name="key")
eval_commands = typer.Typer(no_args_is_help=True, help="Measure quality.")
main.add_typer(eval_commands, name="eval")


def _fail(error: LLMError) -> typer.Exit:
    typer.secho(str(error), fg="red", err=True)
    return typer.Exit(1)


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


@main.command()
def check(provider: str, model: Annotated[str | None, typer.Argument()] = None) -> None:
    """Send one small request to a model to prove it works. Cloud models charge for it."""
    info = PROVIDERS.get(provider)
    model = model or (info.default_model if info else None)
    if model is None:
        typer.secho(f"Say which {provider} model to check.", fg="red", err=True)
        raise typer.Exit(1)

    async def run() -> None:
        async with open_context(get_settings(), KeyringSecrets()) as context:
            result = await check_model(context.gateway, ModelChoice(provider, model))
        typer.echo(result.card.model_dump_json(indent=2))
        typer.echo(
            f"{result.served_model}: {result.latency_ms / 1000:.1f} s, {result.attempts} attempt(s)"
        )

    try:
        asyncio.run(run())
    except LLMError as error:
        raise _fail(error) from error


@key_commands.command("list")
def list_keys() -> None:
    """Show where each provider's key comes from, never the key itself."""
    registry = ProviderRegistry(get_settings(), KeyringSecrets())
    for info in PROVIDERS.values():
        typer.echo(f"{info.id:10} {registry.key_source(info.id).replace('_', ' ')}")


@key_commands.command("set")
def set_key(provider: str) -> None:
    """Store a key in the system's credential manager. You're asked for it privately."""
    registry = ProviderRegistry(get_settings(), KeyringSecrets())
    try:
        label = registry.info(provider).label
        registry.set_key(provider, typer.prompt(f"{label} API key", hide_input=True).strip())
    except LLMError as error:
        raise _fail(error) from error
    typer.echo(f"Saved. Try it with: uv run coach check {provider}")


@key_commands.command("delete")
def delete_key(provider: str) -> None:
    """Remove a stored key."""
    try:
        ProviderRegistry(get_settings(), KeyringSecrets()).delete_key(provider)
    except LLMError as error:
        raise _fail(error) from error
    typer.echo("Deleted.")


@eval_commands.command("local-models")
def eval_local_models(
    models: Annotated[list[str], typer.Argument(help="Ollama models to compare.")],
) -> None:
    """Compare local models on grading and exercise writing. Takes several minutes each."""
    settings = get_settings()
    cases = local_models.load_cases(settings.evals_dir / "local_models.yaml")
    report_path = settings.evals_dir / "reports" / "local-models.md"

    async def run() -> None:
        reports = []
        async with open_context(settings, KeyringSecrets()) as context:
            for model in models:
                choice = ModelChoice("ollama", model)
                reports.append(
                    await local_models.evaluate(context.gateway, choice, cases, typer.echo)
                )
        note = f"Run on {date.today()}. Thinking was off."
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(
            local_models.to_markdown(reports, note), encoding="utf-8", newline="\n"
        )

    try:
        asyncio.run(run())
    except LLMError as error:
        raise _fail(error) from error
    typer.echo(f"Report written to {report_path}")
