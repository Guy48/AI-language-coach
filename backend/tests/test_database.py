from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from coach.db.models import Base, LearnerWord, utcnow
from coach.db.session import open_database


def test_migrations_match_the_models(session: Session):
    context = MigrationContext.configure(session.connection())
    assert compare_metadata(context, Base.metadata) == []


def test_reopening_keeps_the_data(tmp_path: Path):
    from coach.services.learners import create_learner, list_learners

    for expected in (1, 2):
        factory = open_database(tmp_path / "coach.db")
        with factory.begin() as session:
            create_learner(session, "Ana")
        with factory() as session:
            assert len(list_learners(session)) == expected
        factory.kw["bind"].dispose()


def test_foreign_keys_are_enforced(session: Session):
    session.add(LearnerWord(learner_id=99, lexeme_id=99, state=1, due=utcnow()))
    with pytest.raises(IntegrityError):
        session.flush()
