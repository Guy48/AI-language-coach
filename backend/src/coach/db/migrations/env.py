from alembic import context

from coach.db.models import Base, UTCDateTime


def render_item(type_, obj, _autogen_context):
    # Keeps old migrations working even if our own column type moves or changes.
    return "sa.DateTime()" if type_ == "type" and isinstance(obj, UTCDateTime) else False


context.configure(
    connection=context.config.attributes["connection"],
    target_metadata=Base.metadata,
    render_as_batch=True,  # SQLite can't alter most things in place
    render_item=render_item,
)

with context.begin_transaction():
    context.run_migrations()
