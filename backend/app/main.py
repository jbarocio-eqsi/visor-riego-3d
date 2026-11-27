from fastapi import FastAPI

from app.api import designs, projects, sprinkler_types, terrain, webodm_flows
from app.config import Settings
from app.db import init_db, make_engine


def create_app(settings: Settings | None = None) -> FastAPI:
    app = FastAPI()
    app.state.settings = settings if settings is not None else Settings()
    app.state.engine = make_engine(app.state.settings.database_url)
    init_db(app.state.engine)
    app.include_router(projects.router, prefix="/api")
    app.include_router(sprinkler_types.router, prefix="/api")
    app.include_router(terrain.router, prefix="/api")
    app.include_router(designs.router, prefix="/api")
    app.include_router(webodm_flows.router, prefix="/api")

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
