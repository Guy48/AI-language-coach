"""How well the agents and the MCP tools work with a real model.

Everything runs on a copy of your database, with a made-up learner. Your own progress is neither
changed nor sent to a model.
"""

import asyncio
import sqlite3
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager, closing
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time
from itertools import batched
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

import yaml
from mcp import Client
from mcp.types import TextContent
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from coach.agents.grade import grade_exercise
from coach.agents.make import make_exercise
from coach.agents.trace import Action, Step, Trace
from coach.config import Settings
from coach.context import AppContext, open_context
from coach.db.models import Lexeme, LLMCall
from coach.evaluation.local_models import GradingCase
from coach.exercises.catalog import CATALOG, GRAMMAR_PRACTICE, READING, WRITING
from coach.exercises.content import Content, Fix, Task, Verdict
from coach.exercises.grading import normalize
from coach.llm.base import (
    Completion,
    LLMError,
    LLMRequest,
    Message,
    ToolResult,
    ToolSpec,
    UserMessage,
)
from coach.llm.gateway import LLMGateway
from coach.llm.secrets import SecretStore
from coach.mcp_server.schemas import Recall
from coach.mcp_server.server import RATINGS, READ_TOOLS, create_server
from coach.rag.embed import Embedder, LocalEmbedder
from coach.services import knowledge, learners, practice, vocabulary
from coach.services.model_settings import AgentRole, ModelChoice, get_choice, set_choice

# One that teaches grammar and one about a theme, which together cover every step of the graph.
EXERCISES_TO_MAKE = (GRAMMAR_PRACTICE.key, READING.key)
ANSWERS_PER_EXERCISE = 8
# Requests a model gets for each question before it has to have an answer.
MAX_ROUNDS = 6
BENCHMARK = "benchmark"
ERROR = " (error)"


# --- Cases ------------------------------------------------------------------------------


class SampleWord(BaseModel):
    word: str
    recall: Recall
    day: date


class KnownMistake(BaseModel):
    wrong: str
    right: str


class SampleAnswer(BaseModel):
    exercise: str
    focus: str
    day: date
    score: float
    mistakes: list[KnownMistake] = []


class SampleLearner(BaseModel):
    name: str
    level: str
    words: list[SampleWord]
    answers: list[SampleAnswer]


class Question(BaseModel):
    ask: str
    answers: list[str]


class PlantedMistake(BaseModel):
    wrong: str
    right: list[str]


class TextCase(BaseModel):
    task: str
    text: str
    mistakes: list[PlantedMistake]


class Cases(BaseModel):
    learner: SampleLearner
    questions: list[Question]
    grading: list[GradingCase]
    texts: list[TextCase]


def load_cases(path: Path) -> Cases:
    return Cases.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


# --- A safe place to run them -----------------------------------------------------------


class RequestLimitReached(Exception):
    pass


class PacedGateway(LLMGateway):
    """Waits between requests and stops at a limit, to stay within a free tier."""

    def __init__(self, context: AppContext, limit: int, pause: float):
        super().__init__(context.registry, context.sessions)
        self._limit = limit
        self._pause = pause
        self._used = 0

    async def _call(self, target, request: LLMRequest) -> Completion:
        if self._used >= self._limit:
            raise RequestLimitReached(f"Reached the limit of {self._limit} requests.")
        if self._used:
            await asyncio.sleep(self._pause)
        self._used += 1
        return await super()._call(target, request)


@dataclass(frozen=True)
class Lab:
    context: AppContext
    learner_id: int
    language: str


@asynccontextmanager
async def open_lab(
    settings: Settings,
    secrets: SecretStore,
    language: str,
    learner: SampleLearner,
    *,
    limit: int,
    pause: float,
    choice: ModelChoice | None = None,
    embedder: Embedder | None = None,
) -> AsyncIterator[Lab]:
    with TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        copy = settings.model_copy(update={"data_dir": Path(folder)})
        _copy_database(settings.data_dir / "coach.db", copy.data_dir / "coach.db")
        # The downloaded embedding model is only read, so there's no need to copy it.
        embedder = embedder or LocalEmbedder(settings.data_dir / "models")
        async with open_context(copy, secrets, embedder) as context:
            with context.sessions.begin() as session:
                # So that the report only counts this run.
                session.execute(delete(LLMCall))
                learner_id = add_sample_learner(session, language, learner)
                if choice:
                    for role in AgentRole:
                        set_choice(session, role, choice)
            paced = replace(context, gateway=PacedGateway(context, limit, pause))
            yield Lab(paced, learner_id, language)


async def collect[T](
    running: AsyncIterator[T], progress: Callable[[str], None]
) -> tuple[list[T], str]:
    """Returns the results, and why the run stopped early if it did."""
    results: list[T] = []
    stopped = ""
    try:
        async for result in running:
            results.append(result)
            progress(str(result))
    # An error during an MCP session arrives inside a group, hence the star.
    except* (LLMError, RequestLimitReached) as group:
        error: BaseException = group
        while isinstance(error, BaseExceptionGroup):
            error = error.exceptions[0]
        stopped = str(error)
    return results, stopped


def _copy_database(source: Path, target: Path) -> None:
    """A consistent copy, even while the app is running."""
    with (
        closing(sqlite3.connect(f"{source.resolve().as_uri()}?mode=ro", uri=True)) as original,
        closing(sqlite3.connect(target)) as copy,
    ):
        original.backup(copy)


def add_sample_learner(session: Session, language: str, sample: SampleLearner) -> int:
    learner = learners.create_learner(session, sample.name, [language])
    learner.languages[0].cefr_level = sample.level
    for item in sample.words:
        lexeme_id = session.scalars(
            select(Lexeme.id)
            .where(Lexeme.language == language, Lexeme.lemma == item.word)
            .order_by(Lexeme.frequency_rank)
        ).first()
        if lexeme_id is None:
            raise ValueError(f"{item.word} isn't in the vocabulary")
        vocabulary.review_word(
            session, learner.id, lexeme_id, RATINGS[item.recall], _noon(item.day)
        )
    grammar = {point.key: point.id for point in knowledge.list_grammar(session, language)}
    for item in sample.answers:
        grammar_id = grammar.get(item.focus)
        content = Content(
            tasks=[], focus=item.focus, grammar_key=item.focus if grammar_id else None
        )
        exercise = practice.save_exercise(
            session, learner.id, language, item.exercise, content.model_dump()
        )
        practice.record_attempt(
            session,
            learner.id,
            exercise.id,
            answer={"text": ""},
            score=item.score,
            mistakes=[
                practice.NewMistake("grammar", m.wrong, m.right, grammar_point_id=grammar_id)
                for m in item.mistakes
            ],
            grammar_scores={grammar_id: item.score} if grammar_id else {},
            now=_noon(item.day),
        )
    return learner.id


def _noon(day: date) -> datetime:
    return datetime.combine(day, time(12), UTC)


# --- Questions answered with the MCP tools ------------------------------------------------


@dataclass(frozen=True)
class Answered:
    question: Question
    reply: str
    correct: bool
    requests: int
    # The tools used, in order. Those that returned an error are marked.
    tools: list[str]

    def __str__(self) -> str:
        return f"{'Right' if self.correct else 'Wrong'}: {self.question.ask}"


async def answer_questions(lab: Lab, cases: Cases) -> AsyncIterator[Answered]:
    """Let a model answer with the same server an outside app gets."""
    with lab.context.sessions() as session:
        choice = get_choice(session, AgentRole.RETRIEVAL)
        easiest_sentence = _easiest_sentence(session, lab)
    async with Client(create_server(lab.context, lab.learner_id)) as client:
        tools = [
            ToolSpec(tool.name, tool.description or "", tool.input_schema)
            for tool in (await client.list_tools()).tools
        ]
        system = (
            f"{client.instructions}\n\nAnswer the learner's question using only the tools. End "
            "with a line that says 'Answer: ' and then only the answer."
        )
        for question in cases.questions:
            messages: list[Message] = [UserMessage(question.ask)]
            used: list[str] = []
            reply, requests = "", 0
            while requests < MAX_ROUNDS:
                completion = await lab.context.gateway.complete(
                    BENCHMARK, messages, system=system, tools=tools, choice=choice
                )
                requests += 1
                reply = completion.message.text
                if not completion.message.tool_calls:
                    break
                messages.append(completion.message)
                for call in completion.message.tool_calls:
                    result = await client.call_tool(call.name, call.arguments)
                    text = "\n".join(c.text for c in result.content if isinstance(c, TextContent))
                    failed = bool(result.is_error)
                    messages.append(ToolResult(call.id, call.name, text, is_error=failed))
                    used.append(call.name + ERROR if failed else call.name)
            expected = {
                normalize(answer.replace("{easiest_sentence}", easiest_sentence))
                for answer in question.answers
            }
            given = final_answer(reply)
            yield Answered(question, given, normalize(given) in expected, requests, used)


def _easiest_sentence(session: Session, lab: Lab) -> str:
    [word] = vocabulary.due_words(session, lab.learner_id, lab.language, limit=1)
    [sentence] = knowledge.find_sentences(session, word.lexeme_id, limit=1)
    return sentence.translation


def final_answer(reply: str) -> str:
    """What follows the last "Answer:", or the whole reply when a model forgets to write it."""
    return reply.rpartition("Answer:")[2].strip().strip("*").strip()


def questions_to_markdown(results: list[Answered], cases: Cases) -> str:
    tools = [tool for result in results for tool in result.tools]
    errors = [tool for tool in tools if tool.endswith(ERROR)]
    lines = [
        f"**{sum(r.correct for r in results)} of {len(results)} questions answered correctly.** "
        f"The model made {len(tools)} tool calls and used {len(set(tools) - set(errors))} of the "
        f"{len(READ_TOOLS)} tools it had. {len(errors)} calls returned an error.",
        "",
        *_unfinished(len(cases.questions) - len(results), "questions"),
        "| Question | Answer given | Right | Tools used | Requests |",
        "|---|---|:-:|---|---|",
    ]
    lines += [
        f"| {r.question.ask} | {_cell(r.reply)} | {_tick(r.correct)} "
        f"| {', '.join(f'`{tool}`' for tool in r.tools)} | {r.requests} |"
        for r in results
    ]
    return "\n".join(lines)


# --- Grading by the Evaluation agent ------------------------------------------------------


@dataclass(frozen=True)
class Graded:
    case: GradingCase
    verdict: Verdict

    @property
    def right(self) -> bool:
        return self.verdict.correct == self.case.correct

    def __str__(self) -> str:
        return f"{'Right' if self.right else 'Wrong'}: {self.case.answer}"


@dataclass(frozen=True)
class Reviewed:
    case: TextCase
    verdict: Verdict

    @property
    def found(self) -> list[PlantedMistake]:
        return [m for m in self.case.mistakes if any(_fixes(fix, m) for fix in self.verdict.fixes)]

    @property
    def extra(self) -> list[Fix]:
        """Corrections of something that isn't a mistake."""
        return [
            fix for fix in self.verdict.fixes if not any(_fixes(fix, m) for m in self.case.mistakes)
        ]

    def __str__(self) -> str:
        return (
            f"Found {len(self.found)} of {len(self.case.mistakes)} mistakes, and corrected "
            f"{len(self.extra)} things that were right"
        )


def _fixes(fix: Fix, mistake: PlantedMistake) -> bool:
    before, after = normalize(fix.learner_text).split(), normalize(fix.correction).split()
    return mistake.wrong in before and any(right in after for right in mistake.right)


async def grade_answers(lab: Lab, cases: Cases) -> AsyncIterator[Graded | Reviewed]:
    """Send labelled answers and texts through the same graph that grades real ones."""
    for batch in batched(cases.grading, ANSWERS_PER_EXERCISE):
        content = Content(
            tasks=[
                Task(prompt=GRAMMAR_PRACTICE.task_label + case.english, answers=[case.reference])
                for case in batch
            ]
        )
        verdicts = await _grade(lab, GRAMMAR_PRACTICE.key, content, [c.answer for c in batch])
        for case, verdict in zip(batch, verdicts, strict=True):
            yield Graded(case, verdict)
    for case in cases.texts:
        content = Content(
            intro=case.task, tasks=[Task(prompt="Write 3 to 6 sentences.", answers=[""])]
        )
        [verdict] = await _grade(lab, WRITING.key, content, [case.text])
        yield Reviewed(case, verdict)


async def _grade(lab: Lab, kind: str, content: Content, answers: list[str]) -> list[Verdict]:
    with lab.context.sessions.begin() as session:
        exercise_id = practice.save_exercise(
            session, lab.learner_id, lab.language, kind, content.model_dump()
        ).id
    return (await grade_exercise(lab.context, lab.learner_id, exercise_id, answers)).verdicts


def grading_to_markdown(results: list[Graded | Reviewed], cases: Cases) -> str:
    graded = [result for result in results if isinstance(result, Graded)]
    texts = [result for result in results if isinstance(result, Reviewed)]
    unsure = sum(g.verdict.correct is None for g in graded)
    rejected = sum(g.case.correct and g.verdict.correct is False for g in graded)
    accepted = sum(not g.case.correct and g.verdict.correct is True for g in graded)
    lines = [
        "## Short answers",
        "",
        f"**{sum(g.right for g in graded)} of {len(graded)} graded correctly.** "
        f"{rejected} right answers were rejected, {accepted} wrong answers were accepted, and "
        f"{unsure} couldn't be judged.",
        "",
        "| Task | Answer | Really | Graded as | The agent's explanation |",
        "|---|---|---|---|---|",
    ]
    words = {True: "right", False: "wrong", None: "unsure"}
    total = len(cases.grading) + len(cases.texts)
    lines = [*_unfinished(total - len(results), "answers and texts"), *lines]
    lines += [
        f"| {g.case.english} | {g.case.answer} | {words[g.case.correct]} "
        f"| {words[g.verdict.correct]}{'' if g.right else ' ✗'} | {_cell(g.verdict.explanation)} |"
        for g in graded
    ]
    lines += ["", "## Longer texts", ""]
    for result in texts:
        lines += [f"> {result.case.text}", "", f"**{result}.**", ""]
        lines += [
            f"- {fix.learner_text} → {fix.correction}: {fix.explanation}"
            + (" ✗" if fix in result.extra else "")
            for fix in result.verdict.fixes
        ]
        lines += [f"- Missed: {m.wrong}" for m in result.case.mistakes if m not in result.found]
        lines += ["", f"Comment to the learner: {result.verdict.explanation}", ""]
    return "\n".join(lines).rstrip()


# --- Exercises made by all the agents -----------------------------------------------------


@dataclass(frozen=True)
class Made:
    name: str
    content: Content
    steps: list[Step]

    @property
    def backups(self) -> int:
        return sum(step.action is Action.BACKUP for step in self.steps)

    def __str__(self) -> str:
        return f"{self.name}: {self.content.focus}, {self.backups} backups used"


async def make_exercises(lab: Lab, _cases: Cases) -> AsyncIterator[Made]:
    for key in EXERCISES_TO_MAKE:
        trace = Trace()
        exercise_id = await make_exercise(lab.context, trace, lab.learner_id, lab.language, key)
        with lab.context.sessions() as session:
            row = practice.get_exercise(session, lab.learner_id, exercise_id)
            yield Made(CATALOG[key].name, Content.model_validate(row.content), trace.steps)


def exercises_to_markdown(results: list[Made], _cases: Cases) -> str:
    parts = _unfinished(len(EXERCISES_TO_MAKE) - len(results), "exercises")
    for made in results:
        content = made.content
        parts += [
            f"## {made.name}",
            "",
            f"**About:** {content.focus}. **Why, for the learner:** {content.reason}",
            "",
            "| Agent | Step | What happened |",
            "|---|---|---|",
        ]
        parts += [f"| {s.agent} | {s.action} | {_describe(s)} |" for s in made.steps]
        parts += ["", "The exercise:", "", *(f"> {line}" for line in content.intro.split("\n")), ""]
        parts += [
            f"{number}. {task.prompt} *({' / '.join(task.answers)})*"
            for number, task in enumerate(content.tasks, 1)
        ]
        cited = f" (cites {', '.join(content.source_ids)})" if content.source_ids else ""
        parts += ["", f"**Tip:** {content.tip}{cited}", ""]
    return "\n".join(parts).rstrip()


def _describe(step: Step) -> str:
    detail = step.detail
    if step.action is Action.TOOL:
        arguments = ", ".join(f"{key}={value}" for key, value in detail["arguments"].items())
        return _cell(f"`{step.summary}` {arguments}")
    extra = detail.get("reason") or detail.get("problems") or detail.get("why") or ""
    return _cell(f"{step.summary}{f': {extra}' if extra else ''}")


# --- Reports ------------------------------------------------------------------------------


def describe_usage(session: Session) -> str:
    """What the run used, from the app's own record of every request."""
    calls = list(session.scalars(select(LLMCall)))
    if not calls:
        return "No requests were sent."
    models = sorted({call.served_model or call.model for call in calls})
    failed = sum(call.outcome != "ok" for call in calls)
    return (
        f"{len(calls)} requests to {', '.join(models)}, {failed} of which failed. "
        f"{sum(call.input_tokens for call in calls):,} tokens in and "
        f"{sum(call.output_tokens for call in calls):,} out. "
        f"Half took less than {median(call.latency_ms for call in calls) / 1000:.1f} seconds."
    )


def _unfinished(count: int, what: str) -> list[str]:
    """Without this, a run that stopped early would look better than it was."""
    return [f"**Not finished:** {count} more {what}.", ""] if count else []


def _tick(passed: bool) -> str:
    return "✓" if passed else "✗"


def _cell(text: str) -> str:
    """Keep a table row on one line."""
    return " ".join(text.replace("|", "/").split())
