from pathlib import Path

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import storage
from app.db import init_db, make_engine
from app.models import DesignVersion, Project, next_design_version


@pytest.fixture
def session(tmp_path: Path):
    engine = make_engine(f"sqlite:///{(tmp_path / 'db' / 'visor.db').as_posix()}")
    try:
        init_db(engine)
        with Session(engine) as session:
            yield session
    finally:
        engine.dispose()


def test_postgresql_engine_enables_pool_pre_ping():
    engine = make_engine("postgresql+psycopg://u:p@localhost/db")
    try:
        assert engine.pool._pre_ping is True
    finally:
        engine.dispose()


def make_design(project_id: int, version: int) -> DesignVersion:
    return DesignVersion(
        project_id=project_id,
        version=version,
        filename=f"v{version}.dxf",
        source_epsg=32614,
        base_ref="upload:example",
        summary={},
        warnings=[],
    )


def test_design_versions_increment_per_project(session: Session):
    first = Project(name="A")
    second = Project(name="B")
    session.add_all([first, second])
    session.flush()

    for project, expected in [(first, 1), (first, 2), (second, 1)]:
        version = next_design_version(session, project.id)
        assert version == expected
        session.add(make_design(project.id, version))
        session.flush()

    assert [design.version for design in first.designs] == [1, 2]
    assert [design.version for design in second.designs] == [1]


def test_project_dir_layout(tmp_path: Path):
    expected = tmp_path / "projects" / "42"
    assert storage.project_dir(tmp_path, 42) == expected
    assert not expected.parent.exists()
    assert storage.ensure_project_dir(tmp_path, 42) == expected
    assert (expected / "designs").is_dir()
    assert (expected / "uploads").is_dir()
    assert storage.ensure_project_dir(tmp_path, 42) == expected


def test_design_version_is_unique_per_project(session: Session):
    project = Project(name="A")
    session.add(project)
    session.flush()
    session.add(make_design(project.id, 1))
    session.flush()
    session.add(make_design(project.id, 1))

    with pytest.raises(IntegrityError):
        session.flush()
    session.rollback()
