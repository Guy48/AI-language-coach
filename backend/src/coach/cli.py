"""The commands: `uv run coach <command>`."""

import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import typer
import uvicorn

from coach.api.app import create_app
from coach.config import Settings
from coach.context import open_context
from coach.evaluation import grading, retrieval
from coach.mcp_server.server import create_server
from coach.services import learners

main = typer.Typer(no_args_is_help=True, help="AI language coach.")
eval_commands = typer.Typer(no_args_is_help=True, help="Measure quality, and write a report.")
main.add_typer(eval_commands, name="eval")


@main.command()
def serve(reload: bool = False) -> None:
    """Run the API server. It has no login, so it only listens on this computer."""
    uvicorn.run("coach.api.app:create_app", factory=True, host="127.0.0.1", reload=reload)


@main.command()
def mcp() -> None:
    """Let an outside app such as Claude Desktop read your learning data, over stdio."""
    with open_context(Settings()) as context:
        with context.sessions() as session:
            people = learners.list_learners(session)
        if not people:
            raise typer.BadParameter("Open the app and choose a language first.")
        asyncio.run(create_server(context, people[0].id).run_stdio_async())


@main.command()
def openapi() -> None:
    """Print the API schema that the frontend types are generated from."""
    typer.echo(json.dumps(create_app().openapi(), indent=2))


@eval_commands.command("retrieval")
def eval_retrieval(language: str = "es") -> None:
    """Compare the search methods. Needs the language installed, and no language model."""
    settings = Settings()
    cases = retrieval.load_cases(
        settings.evals_dir / "retrieval_cases.yaml",
        settings.languages_dir / language / "retrieval_cases.yaml",
    )
    with open_context(settings) as context, context.sessions() as session:
        report = retrieval.compare(session, context.embedder, cases, language)
    _save(settings.evals_dir / "reports" / f"retrieval-{language}.md", report)


@eval_commands.command("grading")
def eval_grading(language: str = "es") -> None:
    """Test the Evaluation agent on answers labelled right or wrong. Sends 4 requests."""
    settings = Settings()
    cases = grading.load_cases(settings.languages_dir / language / "grading_cases.yaml")
    # In an empty database, so that your own progress isn't touched.
    with (
        TemporaryDirectory(ignore_cleanup_errors=True) as folder,
        open_context(settings.model_copy(update={"data_dir": Path(folder)})) as context,
    ):
        graded = asyncio.run(grading.evaluate(context, cases, language))
    report = grading.to_markdown(graded, settings.agent_models.get("evaluation", settings.model))
    _save(settings.evals_dir / "reports" / f"grading-{language}.md", report)


def _save(path: Path, report: str) -> None:
    path.write_text(report, encoding="utf-8", newline="\n")
    typer.echo(f"Report written to {path}")
