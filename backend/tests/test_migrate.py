from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import Session

from app.migrate import run_migrations
from app.models import Base, Project


def _url(tmp_path) -> str:
    return f"sqlite:///{(tmp_path / 'visor.db').as_posix()}"


def _version(url: str) -> str | None:
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            return connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar()
    finally:
        engine.dispose()


def test_empty_database_is_migrated_to_head(tmp_path, monkeypatch):
    url = _url(tmp_path)
    monkeypatch.setenv("VISOR_DATABASE_URL", url)

    run_migrations()

    engine = create_engine(url)
    try:
        tables = set(inspect(engine).get_table_names())
    finally:
        engine.dispose()
    assert {"projects", "design_versions", "alembic_version"} <= tables
    assert _version(url) == "0002"


def test_legacy_database_is_adopted_and_keeps_rows(tmp_path, monkeypatch):
    url = _url(tmp_path)
    monkeypatch.setenv("VISOR_DATABASE_URL", url)

    engine = create_engine(url)
    try:
        Base.metadata.create_all(engine, tables=[Base.metadata.tables["projects"],
                                                Base.metadata.tables["design_versions"]])
        with Session(engine) as session:
            session.add(Project(name="Parcela antigua", assets={}))
            session.commit()
    finally:
        engine.dispose()

    run_migrations()

    engine = create_engine(url)
    try:
        with Session(engine) as session:
            names = session.scalars(select(Project.name)).all()
    finally:
        engine.dispose()
    assert names == ["Parcela antigua"]
    assert _version(url) == "0002"


def test_run_migrations_is_idempotent(tmp_path, monkeypatch):
    url = _url(tmp_path)
    monkeypatch.setenv("VISOR_DATABASE_URL", url)

    run_migrations()
    run_migrations()

    assert _version(url) == "0002"
