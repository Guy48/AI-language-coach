"""Who is learning, and at which level."""

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from coach.api.context import Context
from coach.db.models import Learner
from coach.languages.pack import get_pack
from coach.mcp_server.schemas import Level
from coach.services import learners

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


class LearnerIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    languages: list[str] = Field(min_length=1)
    level: Level


class LevelIn(BaseModel):
    level: Level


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


@router.put("/learners/{learner_id}/languages/{language}", response_model=LearnerOut)
def set_level(learner_id: int, language: str, body: LevelIn, context: Context) -> Learner:
    """Change the level in a language, or start learning it."""
    get_pack(context.packs, language)
    with context.sessions.begin() as session:
        return learners.set_level(session, learner_id, language, body.level)
