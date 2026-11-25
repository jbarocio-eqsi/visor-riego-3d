from sqlalchemy.engine import make_url

from alembic import context
from app.config import Settings
from app.db import make_engine
from app.models import Base

database_url = Settings().database_url
options = {
    "target_metadata": Base.metadata,
    "render_as_batch": make_url(database_url).get_backend_name() == "sqlite",
}

if context.is_offline_mode():
    context.configure(url=database_url, literal_binds=True, **options)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = make_engine(database_url)
    try:
        with engine.connect() as connection:
            context.configure(connection=connection, **options)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()
