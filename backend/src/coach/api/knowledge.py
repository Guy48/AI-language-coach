"""Searching the knowledge base."""

from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict

from coach.api.context import Context
from coach.rag.search import search
from coach.services import knowledge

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


@router.get("/knowledge/search")
def search_knowledge(
    context: Context,
    question: Annotated[str, Query(min_length=1, max_length=500)],
    language: str,
    limit: Annotated[int, Query(ge=1, le=20)] = 3,
) -> list[PassageOut]:
    with context.sessions() as session:
        found = search(session, context.embedder, question, language=language, limit=limit)
        return [
            PassageOut(
                key=document.key,
                title=document.title,
                text=document.text,
                sources=[
                    SourceOut.model_validate(source)
                    for source in knowledge.sources_of(session, document)
                ],
            )
            for document in found
        ]
