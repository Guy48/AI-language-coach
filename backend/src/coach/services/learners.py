from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from coach.db.models import Learner, LearnerLanguage
from coach.services.errors import NotFoundError


def create_learner(session: Session, name: str, languages: Sequence[str]) -> Learner:
    learner = Learner(
        name=name,
        languages=[LearnerLanguage(language=language) for language in dict.fromkeys(languages)],
    )
    session.add(learner)
    session.flush()
    return learner


def get_learner(session: Session, learner_id: int) -> Learner:
    learner = session.get(Learner, learner_id, options=[selectinload(Learner.languages)])
    if learner is None:
        raise NotFoundError(f"There is no learner with ID {learner_id}")
    return learner


def list_learners(session: Session) -> list[Learner]:
    return list(
        session.scalars(
            select(Learner).order_by(Learner.id).options(selectinload(Learner.languages))
        )
    )


def add_language(session: Session, learner_id: int, language: str) -> Learner:
    """Start learning another language. Progress in the others is untouched."""
    learner = get_learner(session, learner_id)
    if language not in {row.language for row in learner.languages}:
        learner.languages.append(LearnerLanguage(language=language))
        session.flush()
    return learner
