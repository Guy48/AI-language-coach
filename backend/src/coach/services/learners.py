from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from coach.db.models import Learner, LearnerLanguage
from coach.services.errors import NotFoundError


def create_learner(session: Session, name: str, languages: Sequence[str], level: str) -> Learner:
    rows = [LearnerLanguage(language=language, level=level) for language in languages]
    learner = Learner(name=name, languages=rows)
    session.add(learner)
    session.flush()
    return learner


def get_learner(session: Session, learner_id: int) -> Learner:
    learner = session.get(Learner, learner_id, options=[selectinload(Learner.languages)])
    if learner is None:
        raise NotFoundError(f"There is no learner with ID {learner_id}")
    return learner


def list_learners(session: Session) -> list[Learner]:
    return list(session.scalars(select(Learner).options(selectinload(Learner.languages))))


def rename(session: Session, learner_id: int, name: str) -> Learner:
    learner = get_learner(session, learner_id)
    learner.name = name
    return learner


def set_level(session: Session, learner_id: int, language: str, level: str) -> Learner:
    """Change the level in a language, or start learning it."""
    learner = get_learner(session, learner_id)
    session.merge(LearnerLanguage(learner_id=learner_id, language=language, level=level))
    session.flush()
    session.refresh(learner, ["languages"])
    return learner


def get_level(session: Session, learner_id: int, language: str) -> str:
    """Also checks that this learner is learning the language."""
    row = session.get(LearnerLanguage, (learner_id, language))
    if row is None:
        learning = [row.language for row in get_learner(session, learner_id).languages]
        raise NotFoundError(
            f"The learner isn't learning {language!r}. Use one of: {', '.join(learning)}"
        )
    return row.level
