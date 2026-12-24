from alembic import context
from app.core.db import Base, make_engine
import app.models  # noqa: F401  (register tables)

target_metadata = Base.metadata


def run():
    url = context.config.get_main_option("sqlalchemy.url")  # optional override (tests)
    engine = make_engine(url)
    with engine.connect() as conn:
        context.configure(connection=conn, target_metadata=target_metadata, render_as_batch=conn.dialect.name == "sqlite")
        with context.begin_transaction():
            context.run_migrations()


run()
