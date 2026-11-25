from fastapi.testclient import TestClient
from pytest import fixture

from app.config import Settings
from app.main import create_app


@fixture
def client(tmp_path):
    settings = Settings(
        data_dir=tmp_path,
        database_url=f"sqlite:///{(tmp_path / 'visor.db').as_posix()}",
    )
    with TestClient(create_app(settings)) as test_client:
        yield test_client
