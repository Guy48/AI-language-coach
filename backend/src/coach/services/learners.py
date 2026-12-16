from sqlalchemy import select
from sqlalchemy.orm import Session

from coach.db.models import Learner
from coach.services.errors import NotFoundError


def create_learner(session: Session, name: str, target_language: str = "es") -> Learner:
    learner = Learner(name=name, target_language=target_language)
    session.add(learner)
    session.flush()
    return learner


def get_learner(session: Session, learner_id: int) -> Learner:
    learner = session.get(Learner, learner_id)
    if learner is None:
        raise NotFoundError(f"There is no learner with ID {learner_id}")
    return learner


def list_learners(session: Session) -> list[Learner]:
    return list(session.scalars(select(Learner).order_by(Learner.id)))
