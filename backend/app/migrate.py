"""Aplica las migraciones Alembic al arrancar el backend.

Uso: ``python -m app.migrate``. Las bases creadas antes con
``Base.metadata.create_all`` (tabla ``projects`` sin ``alembic_version``) se
adoptan con ``stamp`` a la revisión ``0001`` antes de ``upgrade head``.
"""

from pathlib import Path

from alembic.config import Config
from sqlalchemy import inspect

from alembic import command
from app.config import Settings
from app.db import make_engine

BASE_REVISION = "0001"
_ALEMBIC_INI = Path(__file__).resolve().parent.parent / "alembic.ini"


def run_migrations() -> None:
    cfg = Config(str(_ALEMBIC_INI))
    engine = make_engine(Settings().database_url)
    try:
        tables = set(inspect(engine).get_table_names())
    finally:
        engine.dispose()

    if "projects" in tables and "alembic_version" not in tables:
        command.stamp(cfg, BASE_REVISION)
    command.upgrade(cfg, "head")


if __name__ == "__main__":
    run_migrations()
