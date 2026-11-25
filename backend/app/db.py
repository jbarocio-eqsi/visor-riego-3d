from collections.abc import Iterator
from pathlib import Path
from urllib.parse import unquote

from fastapi import Request
from sqlalchemy import Engine, create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.models import Base


def make_engine(url: str) -> Engine:
    parsed_url = make_url(url)
    if parsed_url.get_backend_name() != "sqlite":
        return create_engine(parsed_url, pool_pre_ping=True)

    database = parsed_url.database
    if database and database != ":memory:":
        if parsed_url.query.get("uri") in ("true", "1") and database.startswith("file:"):
            database = unquote(database.removeprefix("file:"))
        if database != ":memory:" and parsed_url.query.get("mode") != "memory":
            Path(database).parent.mkdir(parents=True, exist_ok=True)

    return create_engine(parsed_url, connect_args={"check_same_thread": False})


def init_db(engine: Engine) -> None:
    Base.metadata.create_all(engine)


def get_session(request: Request) -> Iterator[Session]:
    """Yield a session using app.state.engine, which Task 8 sets."""
    with Session(request.app.state.engine) as session:
        yield session
