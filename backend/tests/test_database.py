from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from coach.db.models import Base, LearnerWord, utcnow
from coach.db.session import SEARCH_TABLES, alembic_config, open_database, open_engine
from coach.services.learners import create_learner, list_learners


def test_migrations_match_the_models(session: Session):
    def include_name(name: str | None, type_: str, _parents: object) -> bool:
        return not (type_ == "table" and (name or "").startswith(SEARCH_TABLES))

    context = MigrationContext.configure(session.connection(), opts={"include_name": include_name})
    assert compare_metadata(context, Base.metadata) == []


def test_reopening_keeps_the_data(tmp_path: Path):
    for expected in (1, 2):
        factory = open_database(tmp_path / "coach.db")
        with factory.begin() as session:
            create_learner(session, "Ana", ["es"])
        with factory() as session:
            assert len(list_learners(session)) == expected
        factory.kw["bind"].dispose()


def test_foreign_keys_are_enforced(session: Session):
    session.add(LearnerWord(learner_id=99, lexeme_id=99, state=1, due=utcnow()))
    with pytest.raises(IntegrityError):
        session.flush()


def test_upgrading_keeps_a_learners_language_and_level(tmp_path: Path):
    path = tmp_path / "old.db"
    engine = open_engine(path)
    with engine.begin() as connection:
        config = alembic_config()
        config.attributes["connection"] = connection
        command.upgrade(config, "fc4f7acc9fd8")  # the first release
        connection.execute(
            text(
                "INSERT INTO learners (name, target_language, cefr_level, created_at) "
                "VALUES ('Ana', 'es', 'B1', '2026-12-16 10:00:00')"
            )
        )
    engine.dispose()

    factory = open_database(path)
    with factory() as session:
        [learner] = list_learners(session)
        assert [(row.language, row.cefr_level) for row in learner.languages] == [("es", "B1")]
    factory.kw["bind"].dispose()
