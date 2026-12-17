"""Choosing, making and answering exercises."""

from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from coach.agents.grade import grade_exercise
from coach.agents.make import make_exercise
from coach.agents.trace import Step
from coach.api.context import Context
from coach.exercises.catalog import CATALOG
from coach.exercises.content import Content, Verdict
from coach.rag.techniques import Source, Technique
from coach.services import knowledge, learners, practice
from coach.services.errors import NotFoundError, NotReadyError

router = APIRouter(tags=["exercises"])


class ExerciseTypeOut(BaseModel):
    key: str
    name: str
    summary: str
    evidence: str
    source: Source
    techniques: list[Technique]


class TaskOut(BaseModel):
    """Leaves out the answers, which stay on the server until the learner has tried."""

    prompt: str
    hint: str


class ExerciseOut(BaseModel):
    id: int
    type: str
    title: str
    intro: str
    reason: str
    tasks: list[TaskOut]
    tip: str
    sources: list[Source]
    # What the agents did to make it.
    steps: list[Step]


class MakeIn(BaseModel):
    language: str
    type: str
    # How many words a word review has.
    words: Literal[5, 10, 15] = 5


class AnswersIn(BaseModel):
    answers: list[Annotated[str, Field(max_length=1000)]]


class ResultOut(BaseModel):
    verdicts: list[Verdict]
    # Everything that happened, from choosing the topic to grading.
    steps: list[Step]


@router.get("/exercise-types")
def list_exercise_types(context: Context) -> list[ExerciseTypeOut]:
    research = context.research
    return [
        ExerciseTypeOut(
            key=item.key,
            name=item.name,
            summary=item.summary,
            evidence=item.evidence,
            source=research.sources[item.source_id],
            techniques=[research.techniques[key] for key in item.techniques],
        )
        for item in CATALOG.values()
    ]


@router.post("/learners/{learner_id}/exercises", status_code=201)
async def make(learner_id: int, body: MakeIn, context: Context) -> ExerciseOut:
    """Replies when the exercise is ready, which can take a while with a slow model."""
    if body.type not in CATALOG:
        raise NotFoundError(f"There is no exercise type called {body.type}")
    with context.sessions() as session:
        learners.get_level(session, learner_id, body.language)
        if body.language not in knowledge.installed_languages(session):
            raise NotReadyError("Download the materials for this language first.")
    row = await make_exercise(context, learner_id, body.language, body.type, body.words)
    content = Content.model_validate(row.content)
    return ExerciseOut(
        id=row.id,
        type=row.type,
        title=content.title,
        intro=content.intro,
        reason=content.reason,
        tasks=[TaskOut(prompt=task.prompt, hint=task.hint) for task in content.tasks],
        tip=content.tip,
        sources=context.research.find_sources(content.source_ids),
        steps=[Step(**step) for step in row.steps],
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
    return ResultOut(verdicts=verdicts, steps=[Step(**step) for step in steps])
