from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from coach.api.dependencies import Context
from coach.db.models import Learner
from coach.languages.pack import get_pack
from coach.services import learners

router = APIRouter(tags=["learners"])


class LearnerLanguageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    language: str
    cefr_level: str | None


class LearnerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    languages: list[LearnerLanguageOut]


class LearnerIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    languages: list[str] = Field(min_length=1)


class LanguageIn(BaseModel):
    language: str


@router.get("/learners", response_model=list[LearnerOut])
def list_learners(context: Context) -> list[Learner]:
    with context.sessions() as session:
        return learners.list_learners(session)


@router.post("/learners", status_code=201, response_model=LearnerOut)
def create_learner(body: LearnerIn, context: Context) -> Learner:
    for code in body.languages:
        get_pack(context.packs, code)  # rejects languages the app doesn't offer
    with context.sessions.begin() as session:
        return learners.create_learner(session, body.name.strip(), body.languages)


@router.post("/learners/{learner_id}/languages", response_model=LearnerOut)
def add_language(learner_id: int, body: LanguageIn, context: Context) -> Learner:
    get_pack(context.packs, body.language)
    with context.sessions.begin() as session:
        return learners.add_language(session, learner_id, body.language)
