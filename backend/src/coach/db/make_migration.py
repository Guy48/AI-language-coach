"""Write a migration for changes to models.py: `uv run python -m coach.db.make_migration "why"`."""

import sys
import tempfile
from pathlib import Path

from alembic import command

from coach.db.session import alembic_config, open_engine, upgrade

if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        engine = open_engine(Path(folder) / "blank.db")
        upgrade(engine)
        with engine.begin() as connection:
            config = alembic_config()
            config.attributes["connection"] = connection
            command.revision(config, message=sys.argv[1], autogenerate=True)
        engine.dispose()
