"""Database connection and schema upgrades."""

from pathlib import Path

import sqlite_vec
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

MIGRATIONS_DIR = Path(__file__).parent / "migrations"

# Made by coach.rag.index. SQLite adds helper tables that start with the same names.
SEARCH_TABLES = ("chunk_vectors", "chunk_keywords")

type SessionFactory = sessionmaker[Session]


def open_engine(path: Path) -> Engine:
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(f"sqlite:///{path}")

    @event.listens_for(engine, "connect")
    def configure(connection, _record) -> None:
        # Foreign keys are off by default in SQLite. WAL lets the UI read while an agent writes.
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = WAL")
        # Long enough to wait out the import of a new language.
        connection.execute("PRAGMA busy_timeout = 15000")
        connection.enable_load_extension(True)
        sqlite_vec.load(connection)
        connection.enable_load_extension(False)

    return engine


def alembic_config() -> Config:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS_DIR))
    config.set_main_option("file_template", "%%(year)d%%(month).2d%%(day).2d_%%(slug)s")
    return config


def upgrade(engine: Engine) -> None:
    """Create the tables, or bring an older database up to date. Changes nothing on failure."""
    with engine.connect() as connection:
        # SQLite changes a table by replacing it, which it refuses while other tables point to
        # it. So links are checked once at the end. This setting can't change mid-transaction.
        connection.exec_driver_sql("PRAGMA foreign_keys = OFF")
        connection.commit()
        try:
            with connection.begin():
                connection.exec_driver_sql("BEGIN IMMEDIATE")
                config = alembic_config()
                config.attributes["connection"] = connection
                command.upgrade(config, "head")
                broken = connection.exec_driver_sql("PRAGMA foreign_key_check").all()
                if broken:
                    raise RuntimeError(f"The database upgrade broke {len(broken)} links")
        finally:
            connection.exec_driver_sql("PRAGMA foreign_keys = ON")
            connection.commit()


def open_database(path: Path) -> SessionFactory:
    engine = open_engine(path)
    upgrade(engine)
    return sessionmaker(engine, expire_on_commit=False)
