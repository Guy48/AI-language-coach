"""Asking questions about grammar and about how to learn."""

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from coach.agents.ask import ask
from coach.api.context import Context
from coach.services import knowledge, learners

router = APIRouter(tags=["knowledge"])


class SourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    authors: str
    year: int
    title: str
    journal: str
    url: str


class PassageOut(BaseModel):
    key: str
    title: str
    text: str
    sources: list[SourceOut]


class QuestionIn(BaseModel):
    language: str
    question: str = Field(min_length=1, max_length=500)


class AnswerOut(BaseModel):
    # Empty when no model could answer. The passages are then the closest ones.
    answer: str
    passages: list[PassageOut]


@router.post("/learners/{learner_id}/questions")
async def ask_question(learner_id: int, body: QuestionIn, context: Context) -> AnswerOut:
    with context.sessions() as session:
        learners.get_level(session, learner_id, body.language)
    answer, passages = await ask(context, learner_id, body.language, body.question)
    with context.sessions() as session:
        return AnswerOut(
            answer=answer,
            passages=[
                PassageOut(
                    key=passage["key"],
                    title=passage["title"],
                    text=passage["text"],
                    sources=[
                        SourceOut.model_validate(source)
                        for source in knowledge.get_sources(
                            session, [source["source_id"] for source in passage["sources"]]
                        )
                    ],
                )
                for passage in passages
            ],
        )
