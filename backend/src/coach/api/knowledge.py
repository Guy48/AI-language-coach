"""Searching the knowledge base and showing the research behind it."""

from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict

from coach.api.dependencies import Context
from coach.db.models import Technique
from coach.rag.index import KNOWLEDGE, Collection
from coach.rag.search import SearchMode, search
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
    note: str


class TechniqueOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    number: int
    key: str
    name: str
    what: str
    why: str
    sources: list[SourceOut]


class PassageOut(BaseModel):
    collection: Collection
    language: str
    key: str
    title: str
    text: str
    matched_text: str
    score: float
    sources: list[SourceOut]


@router.get("/techniques", response_model=list[TechniqueOut])
def list_techniques(context: Context) -> list[Technique]:
    with context.sessions() as session:
        return knowledge.list_techniques(session)


@router.get("/knowledge/search")
def search_knowledge(
    context: Context,
    q: Annotated[str, Query(min_length=1, max_length=500)],
    language: Annotated[list[str], Query()] = [],  # noqa: B006
    collection: Annotated[list[Collection] | None, Query()] = None,
    mode: SearchMode = SearchMode.HYBRID,
    limit: Annotated[int, Query(ge=1, le=20)] = 5,
) -> list[PassageOut]:
    with context.sessions() as session:
        passages = search(
            session,
            context.embedder,
            q,
            languages=language,
            collections=collection or KNOWLEDGE,
            limit=limit,
            mode=mode,
        )
        sources = knowledge.sources_for(session, passages)
        return [
            PassageOut(
                collection=Collection(passage.document.collection),
                language=passage.document.language,
                key=passage.document.key,
                title=passage.document.title,
                text=passage.document.text,
                matched_text=passage.matched_text,
                score=passage.score,
                sources=[
                    SourceOut.model_validate(source)
                    for source in sources.get(passage.document.id, [])
                ],
            )
            for passage in passages
        ]
