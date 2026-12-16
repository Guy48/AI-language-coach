"""Command line entry point: `uv run coach <command>`."""

import asyncio
import json
import sys
from contextlib import suppress
from datetime import date
from enum import StrEnum
from io import TextIOWrapper
from typing import Annotated

import typer
import uvicorn

from coach import __version__
from coach.api.app import create_app
from coach.config import get_settings
from coach.context import open_context
from coach.evaluation import agents, local_models, retrieval
from coach.languages.download import DownloadError
from coach.languages.install import install, needed_downloads
from coach.languages.pack import get_pack
from coach.llm.base import LLMError
from coach.llm.check import check_model
from coach.llm.registry import PROVIDERS, ProviderRegistry
from coach.llm.secrets import KeyringSecrets
from coach.mcp_server.server import READ_TOOLS, WRITE_TOOLS, create_server
from coach.rag.index import KNOWLEDGE, Collection
from coach.rag.search import SearchMode
from coach.rag.search import search as search_knowledge
from coach.services import knowledge, learners
from coach.services.errors import NotFoundError, NotReadyError
from coach.services.model_settings import ModelChoice

main = typer.Typer(no_args_is_help=True)
key_commands = typer.Typer(no_args_is_help=True, help="Manage API keys for cloud providers.")
main.add_typer(key_commands, name="key")
language_commands = typer.Typer(no_args_is_help=True, help="Manage the languages to learn.")
main.add_typer(language_commands, name="language")
eval_commands = typer.Typer(no_args_is_help=True, help="Measure quality.")
main.add_typer(eval_commands, name="eval")


@main.callback()
def allow_any_text() -> None:
    """AI language coach."""
    # Windows can't print every character to a file or another program. Better a "?" than a crash.
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, TextIOWrapper):
            stream.reconfigure(errors="replace")


def _fail(error: Exception) -> typer.Exit:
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
def mcp(
    learner: Annotated[int | None, typer.Option(help="Learner ID. Defaults to the first.")] = None,
    allow_changes: Annotated[
        bool, typer.Option(help="Also let the connected app save word reviews and results.")
    ] = False,
) -> None:
    """Serve your learning data to an outside app such as Claude Desktop, over stdio."""

    async def run() -> None:
        async with open_context(get_settings(), KeyringSecrets()) as context:
            with context.sessions() as session:
                people = [person.id for person in learners.list_learners(session)]
            if not people:
                raise NotReadyError("Open the app and choose a language first.")
            if learner is not None and learner not in people:
                raise NotFoundError(f"There is no learner with ID {learner}")
            allowed = READ_TOOLS | WRITE_TOOLS if allow_changes else READ_TOOLS
            server = create_server(context, learner or people[0], allowed)
            # The connected app may close suddenly, and then there is nobody left to answer.
            with suppress(OSError):
                await server.run_stdio_async()

    try:
        asyncio.run(run())
    except (NotFoundError, NotReadyError) as error:
        raise _fail(error) from error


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


@main.command()
def search(
    question: str,
    language: Annotated[list[str], typer.Option(help="Also search this language.")] = [],  # noqa: B006
    mode: SearchMode = SearchMode.HYBRID,
    words: Annotated[bool, typer.Option(help="Search words instead of knowledge.")] = False,
    limit: int = 5,
) -> None:
    """Search the knowledge base."""
    collections = (Collection.VOCABULARY,) if words else KNOWLEDGE

    async def run() -> None:
        async with open_context(get_settings(), KeyringSecrets()) as context:
            with context.sessions() as session:
                passages = search_knowledge(
                    session,
                    context.embedder,
                    question,
                    languages=language,
                    collections=collections,
                    limit=limit,
                    mode=mode,
                )
                sources = knowledge.sources_for(session, passages)
                for passage in passages:
                    document = passage.document
                    typer.secho(f"{document.title}  [{document.collection}]", bold=True)
                    typer.echo(f"  {passage.matched_text}")
                    for source in sources.get(document.id, []):
                        typer.echo(f"  - {source.authors} ({source.year}) {source.url}")

    try:
        asyncio.run(run())
    except NotReadyError as error:
        raise _fail(error) from error


@language_commands.command("list")
def list_languages() -> None:
    """Show the languages on offer and which are installed."""

    async def run() -> None:
        async with open_context(get_settings(), KeyringSecrets()) as context:
            with context.sessions() as session:
                installed = knowledge.installed_languages(session)
            for code, pack in context.packs.items():
                state = "installed" if code in installed else "not installed"
                typer.echo(f"{code:4} {pack.manifest.name:12} {state}")

    asyncio.run(run())


@language_commands.command("install")
def install_language(
    code: str,
    yes: Annotated[bool, typer.Option("--yes", help="Agree to the downloads now.")] = False,
) -> None:
    """Download a language's materials, after showing what they are and asking you."""

    async def run() -> None:
        async with open_context(get_settings(), KeyringSecrets()) as context:
            pack = get_pack(context.packs, code)
            downloads = needed_downloads(context.installation, pack)
            typer.echo(f"{pack.manifest.name} needs these downloads:")
            for item in downloads:
                typer.echo(f"  {item.size_mb:6.1f} MB  {item.title}: {item.source}, {item.licence}")
            typer.echo(f"  {sum(item.size_mb for item in downloads):6.1f} MB  in total")
            if not yes:
                typer.confirm("Download them to this computer?", abort=True)
            shown = ""

            def report(step: str, _fraction: float) -> None:
                nonlocal shown
                if step != shown:
                    shown = step
                    typer.echo(step)

            install(context.installation, pack, report)
            typer.echo("Ready.")

    try:
        asyncio.run(run())
    except (NotFoundError, DownloadError) as error:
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


@eval_commands.command("retrieval")
def eval_retrieval(language: str = "es") -> None:
    """Compare the search methods on questions with known answers. Uses no language model."""
    settings = get_settings()

    async def run() -> None:
        async with open_context(settings, KeyringSecrets()) as context:
            pack = get_pack(context.packs, language)
            cases = retrieval.load_cases(
                settings.evals_dir / "retrieval_cases.yaml", pack.folder / "retrieval_cases.yaml"
            )
            with context.sessions() as session:
                if language not in knowledge.installed_languages(session):
                    raise NotReadyError(f"Install {pack.manifest.name} first.")
                for key in retrieval.missing_documents(session, cases, language):
                    typer.echo(f"Not in the knowledge base: {key}")
                report = retrieval.compare(session, context.embedder, cases, language)
        path = settings.evals_dir / "reports" / f"retrieval-{language}.md"
        heading = f"# Retrieval quality: {pack.manifest.name}\n\nRun on {date.today()}.\n\n"
        path.write_text(heading + report, encoding="utf-8", newline="\n")
        typer.echo(report)

    try:
        asyncio.run(run())
    except (NotFoundError, NotReadyError) as error:
        raise _fail(error) from error


class AgentEvaluation(StrEnum):
    TOOLS = "tools"
    GRADING = "grading"
    EXERCISES = "exercises"


AGENT_EVALUATIONS = {
    AgentEvaluation.TOOLS: (
        "Questions answered with the MCP tools",
        agents.answer_questions,
        agents.questions_to_markdown,
    ),
    AgentEvaluation.GRADING: (
        "Grading by the Evaluation agent",
        agents.grade_answers,
        agents.grading_to_markdown,
    ),
    AgentEvaluation.EXERCISES: (
        "Exercises made by the agents",
        agents.make_exercises,
        agents.exercises_to_markdown,
    ),
}


@eval_commands.command("agents")
def eval_agents(
    what: AgentEvaluation,
    language: str = "es",
    max_requests: Annotated[int, typer.Option(help="Stop after this many requests.")] = 25,
    pause: Annotated[float, typer.Option(help="Seconds to wait between requests.")] = 5,
    model: Annotated[
        str | None, typer.Option(help="Use this for every agent, such as ollama/qwen3.5:2b.")
    ] = None,
) -> None:
    """Test the agents with the models chosen in Settings, on a copy of your data."""
    settings = get_settings()
    title, run_cases, to_markdown = AGENT_EVALUATIONS[what]
    choice = None
    if model:
        provider, _, name = model.partition("/")
        if provider not in PROVIDERS or not name:
            raise typer.BadParameter("Write it as provider/model, such as ollama/qwen3.5:2b")
        choice = ModelChoice(provider, name)
    path = settings.evals_dir / "reports" / f"{what}-{language}.md"

    async def run() -> None:
        secrets = KeyringSecrets()
        async with open_context(settings, secrets) as context:
            pack = get_pack(context.packs, language)
            with context.sessions() as session:
                if language not in knowledge.installed_languages(session):
                    raise NotReadyError(f"Install {pack.manifest.name} first.")
        cases = agents.load_cases(pack.folder / "agent_cases.yaml")
        async with agents.open_lab(
            settings,
            secrets,
            language,
            cases.learner,
            limit=max_requests,
            pause=pause,
            choice=choice,
        ) as lab:
            results, stopped = await agents.collect(run_cases(lab, cases), typer.echo)
            with lab.context.sessions() as session:
                usage = agents.describe_usage(session)
        if stopped:
            usage += f" The run stopped early: {stopped}"
        typer.echo(usage)
        if results:
            heading = f"# {title}: {pack.manifest.name}\n\nRun on {date.today()}. {usage}\n\n"
            report = heading + to_markdown(results, cases) + "\n"
            path.write_text(report, encoding="utf-8", newline="\n")
            typer.echo(f"Report written to {path}")

    try:
        asyncio.run(run())
    except (FileNotFoundError, NotFoundError, NotReadyError) as error:
        raise _fail(error) from error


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
