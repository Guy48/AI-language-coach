"""Choosing, making and answering exercises."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from coach.agents.grade import grade_exercise
from coach.agents.runs import Run, Runs, RunState
from coach.agents.trace import Action
from coach.api.dependencies import Context
from coach.api.knowledge import SourceOut, TechniqueOut
from coach.db.models import Exercise
from coach.exercises.catalog import CATALOG
from coach.exercises.content import Content, Verdict
from coach.services import knowledge, learners, practice
from coach.services.errors import NotFoundError, NotReadyError

router = APIRouter(tags=["exercises"])


def _get_runs(request: Request) -> Runs:
    return request.app.state.runs


RunsDep = Annotated[Runs, Depends(_get_runs)]


class ExerciseTypeOut(BaseModel):
    key: str
    name: str
    summary: str
    uses_agents: bool
    techniques: list[TechniqueOut]


class StepOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    agent: str
    action: Action
    summary: str
    detail: dict[str, Any]
    duration_ms: int


class TaskOut(BaseModel):
    """Leaves out the answers, which stay on the server until the learner has tried."""

    prompt: str
    hint: str


class ExerciseOut(BaseModel):
    id: int
    type: str
    language: str
    intro: str
    reason: str
    tasks: list[TaskOut]
    tip: str
    sources: list[SourceOut]


class RunOut(BaseModel):
    id: str
    state: RunState
    steps: list[StepOut]
    exercise: ExerciseOut | None
    error: str | None


class MakeIn(BaseModel):
    language: str
    type: str


class AnswersIn(BaseModel):
    answers: list[Annotated[str, Field(max_length=1000)]]


class ResultOut(BaseModel):
    verdicts: list[Verdict]
    # Everything that happened, from choosing the topic to grading.
    steps: list[StepOut]


@router.get("/exercise-types")
def list_exercise_types(context: Context) -> list[ExerciseTypeOut]:
    with context.sessions() as session:
        techniques = {t.key: t for t in knowledge.list_techniques(session)}
    return [
        ExerciseTypeOut(
            key=item.key,
            name=item.name,
            summary=item.summary,
            uses_agents=item.uses_agents,
            techniques=[
                TechniqueOut.model_validate(techniques[key])
                for key in item.techniques
                if key in techniques
            ],
        )
        for item in CATALOG.values()
    ]


@router.post("/learners/{learner_id}/exercises", status_code=202)
async def make(learner_id: int, body: MakeIn, context: Context, runs: RunsDep) -> RunOut:
    """Start making an exercise. Ask for the run again to follow the progress."""
    if body.type not in CATALOG:
        raise NotFoundError(f"There is no exercise type called {body.type}")
    with context.sessions() as session:
        learner = learners.get_learner(session, learner_id)
        if body.language not in {row.language for row in learner.languages}:
            raise NotFoundError(f"{learner.name} isn't learning {body.language}")
        if body.language not in knowledge.installed_languages(session):
            raise NotReadyError("Download this language's materials first.")
    return _describe(context, runs.start(learner_id, body.language, body.type))


@router.get("/learners/{learner_id}/runs/{run_id}")
async def get_run(learner_id: int, run_id: str, context: Context, runs: RunsDep) -> RunOut:
    return _describe(context, runs.get(learner_id, run_id))


@router.post("/learners/{learner_id}/exercises/{exercise_id}/answers")
async def answer(learner_id: int, exercise_id: int, body: AnswersIn, context: Context) -> ResultOut:
    verdicts = await grade_exercise(context, learner_id, exercise_id, body.answers)
    with context.sessions() as session:
        steps = practice.list_steps(session, exercise_id)
        return ResultOut(verdicts=verdicts, steps=[StepOut.model_validate(step) for step in steps])


def _describe(context: Context, run: Run) -> RunOut:
    exercise = None
    if run.exercise_id is not None:
        with context.sessions() as session:
            row = practice.get_exercise(session, run.learner_id, run.exercise_id)
            exercise = _to_out(session, row)
    return RunOut(
        id=run.id,
        state=run.state,
        steps=[StepOut.model_validate(step) for step in run.trace.steps],
        exercise=exercise,
        error=run.error,
    )


def _to_out(session: Session, exercise: Exercise) -> ExerciseOut:
    content = Content.model_validate(exercise.content)
    return ExerciseOut(
        id=exercise.id,
        type=exercise.type,
        language=exercise.language,
        intro=content.intro,
        reason=content.reason,
        tasks=[TaskOut(prompt=task.prompt, hint=task.hint) for task in content.tasks],
        tip=content.tip,
        sources=[
            SourceOut.model_validate(source)
            for source in knowledge.get_sources(session, content.source_ids)
        ],
    )
