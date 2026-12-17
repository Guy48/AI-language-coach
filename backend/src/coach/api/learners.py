"""Who is learning, at which level, and how it's going."""

from datetime import date, datetime, timedelta

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from coach.api.context import Context
from coach.db.models import Learner
from coach.languages.pack import get_pack
from coach.mcp_server.schemas import Level
from coach.services import knowledge, learners, practice, vocabulary

router = APIRouter(tags=["learners"])


class LearnerLanguageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    language: str
    level: Level


class LearnerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    languages: list[LearnerLanguageOut]


class NameIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=100)


class LearnerIn(NameIn):
    languages: set[str] = Field(min_length=1)
    level: Level


class LevelIn(BaseModel):
    level: Level


class DayOut(BaseModel):
    day: date
    exercises: int


class GrammarOut(BaseModel):
    title: str
    # From 0 to 1.
    mastery: float


class ProgressOut(BaseModel):
    exercises: int
    # From 0 to 1, or None before the first exercise.
    average_score: float | None
    words_learning: int
    words_due: int
    # The last seven days, ending today.
    week: list[DayOut]
    # The topics practised so far, weakest first.
    grammar: list[GrammarOut]


@router.get("/learners", response_model=list[LearnerOut])
def list_learners(context: Context) -> list[Learner]:
    with context.sessions() as session:
        return learners.list_learners(session)


@router.post("/learners", status_code=201, response_model=LearnerOut)
def create_learner(body: LearnerIn, context: Context) -> Learner:
    for code in body.languages:
        get_pack(context.packs, code)  # rejects languages that the app doesn't offer
    with context.sessions.begin() as session:
        return learners.create_learner(session, body.name, body.languages, body.level)


@router.put("/learners/{learner_id}", response_model=LearnerOut)
def rename_learner(learner_id: int, body: NameIn, context: Context) -> Learner:
    with context.sessions.begin() as session:
        return learners.rename(session, learner_id, body.name)


@router.put("/learners/{learner_id}/languages/{language}", response_model=LearnerOut)
def set_level(learner_id: int, language: str, body: LevelIn, context: Context) -> Learner:
    """Change the level in a language, or start learning it."""
    get_pack(context.packs, language)
    with context.sessions.begin() as session:
        return learners.set_level(session, learner_id, language, body.level)


@router.get("/learners/{learner_id}/languages/{language}/progress")
def get_progress(learner_id: int, language: str, context: Context) -> ProgressOut:
    with context.sessions() as session:
        learners.get_level(session, learner_id, language)
        made = practice.history(session, learner_id, language)
        words_learning, words_due = vocabulary.count_words(session, learner_id, language)
        titles = {note.key: note.title for note in knowledge.list_grammar(session, language)}
        grammar = practice.practised_grammar(session, learner_id, language)

    # The database keeps UTC. The learner's day is the one on this computer.
    days = [row.answered_at.astimezone().date() for row in made if row.answered_at]
    today = datetime.now().date()
    scores = [row.score for row in made if row.score is not None]
    return ProgressOut(
        exercises=len(scores),
        average_score=sum(scores) / len(scores) if scores else None,
        words_learning=words_learning,
        words_due=words_due,
        week=[
            DayOut(day=day, exercises=days.count(day))
            for day in (today - timedelta(days=back) for back in range(6, -1, -1))
        ],
        grammar=[
            GrammarOut(title=titles[row.key], mastery=row.mastery)
            for row in grammar
            if row.key in titles
        ],
    )
