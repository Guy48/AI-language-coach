from alembic import context

from coach.db.models import Base, UTCDateTime
from coach.db.session import SEARCH_TABLES


def render_item(type_, obj, _autogen_context):
    # Keeps old migrations working even if our own column type moves or changes.
    return "sa.DateTime()" if type_ == "type" and isinstance(obj, UTCDateTime) else False


def include_name(name, type_, _parent_names):
    # The search tables are rebuilt from other data, so migrations leave them alone.
    return not (type_ == "table" and name.startswith(SEARCH_TABLES))


context.configure(
    connection=context.config.attributes["connection"],
    target_metadata=Base.metadata,
    render_as_batch=True,  # SQLite can't alter most things in place
    render_item=render_item,
    include_name=include_name,
)

with context.begin_transaction():
    context.run_migrations()
