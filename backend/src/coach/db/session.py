"""Opening the database."""

from pathlib import Path

import sqlite_vec
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from coach.db.models import Base

type SessionFactory = sessionmaker[Session]


def open_database(path: Path) -> SessionFactory:
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(f"sqlite:///{path}")

    @event.listens_for(engine, "connect")
    def configure(connection, _record) -> None:
        connection.execute("PRAGMA foreign_keys = ON")
        # Lets the page read while a language is being installed.
        connection.execute("PRAGMA journal_mode = WAL")
        connection.enable_load_extension(True)
        sqlite_vec.load(connection)
        connection.enable_load_extension(False)

    Base.metadata.create_all(engine)
    return sessionmaker(engine, expire_on_commit=False)
