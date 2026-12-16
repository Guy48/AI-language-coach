"""Choosing, making and answering exercises."""

from typing import Annotated, Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from coach.agents.grade import grade_exercise
from coach.agents.runs import Run, RunState
from coach.agents.trace import Action
from coach.api.context import Context, ExerciseRuns
from coach.api.knowledge import SourceOut
from coach.context import AppContext
from coach.exercises.catalog import CATALOG
from coach.exercises.content import Content, Verdict
from coach.services import knowledge, learners, practice
from coach.services.errors import NotFoundError

router = APIRouter(tags=["exercises"])


class TechniqueOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    key: str
    name: str
    why: str
    sources: list[SourceOut]


class ExerciseTypeOut(BaseModel):
    key: str
    name: str
    summary: str
    evidence: str
    source: SourceOut | None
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
    state: RunState
    steps: list[StepOut]
    exercise: ExerciseOut | None
    error: str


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
        wanted = [item.source_id for item in CATALOG.values()]
        papers = {source.id: source for source in knowledge.get_sources(session, wanted)}
    return [
        ExerciseTypeOut(
            key=item.key,
            name=item.name,
            summary=item.summary,
            evidence=item.evidence,
            source=papers.get(item.source_id),  # pyright: ignore[reportArgumentType]
            techniques=[
                TechniqueOut.model_validate(techniques[key])
                for key in item.techniques
                if key in techniques
            ],
        )
        for item in CATALOG.values()
    ]


@router.post("/learners/{learner_id}/exercises", status_code=202)
async def make(learner_id: int, body: MakeIn, context: Context, runs: ExerciseRuns) -> None:
    """Start making an exercise. Ask for the run to follow the progress."""
    if body.type not in CATALOG:
        raise NotFoundError(f"There is no exercise type called {body.type}")
    with context.sessions() as session:
        learners.get_level(session, learner_id, body.language)
    runs.start(learner_id, body.language, body.type)


@router.get("/learners/{learner_id}/run")
async def get_run(learner_id: int, context: Context, runs: ExerciseRuns) -> RunOut:
    """The exercise that is being made, or was made last."""
    run = runs.latest.get(learner_id)
    if run is None:
        raise NotFoundError("No exercise has been started.")
    return RunOut(
        state=run.state,
        steps=[StepOut.model_validate(step) for step in run.trace.steps],
        exercise=_get_exercise(context, learner_id, run),
        error=run.error,
    )


@router.post("/learners/{learner_id}/exercises/{exercise_id}/answers")
async def answer(learner_id: int, exercise_id: int, body: AnswersIn, context: Context) -> ResultOut:
    with context.sessions() as session:
        exercise = practice.get_exercise(session, learner_id, exercise_id)
    if len(body.answers) != len(exercise.content["tasks"]):
        raise HTTPException(422, "Send one answer for each task.")
    verdicts = await grade_exercise(context, learner_id, exercise_id, body.answers)
    with context.sessions() as session:
        steps = practice.get_exercise(session, learner_id, exercise_id).steps
    return ResultOut(verdicts=verdicts, steps=[StepOut.model_validate(step) for step in steps])


def _get_exercise(context: AppContext, learner_id: int, run: Run) -> ExerciseOut | None:
    if run.exercise_id is None:
        return None
    with context.sessions() as session:
        row = practice.get_exercise(session, learner_id, run.exercise_id)
        content = Content.model_validate(row.content)
        return ExerciseOut(
            id=row.id,
            type=row.type,
            language=row.language,
            intro=content.intro,
            reason=content.reason,
            tasks=[TaskOut(prompt=task.prompt, hint=task.hint) for task in content.tasks],
            tip=content.tip,
            sources=[
                SourceOut.model_validate(source)
                for source in knowledge.get_sources(session, content.source_ids)
            ],
        )
