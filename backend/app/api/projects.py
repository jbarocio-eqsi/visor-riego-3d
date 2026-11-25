import shutil
from contextlib import ExitStack
from datetime import datetime
from os import link
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Request,
    Response,
    UploadFile,
)
from pydantic import BaseModel, ConfigDict
from rasterio.errors import RasterioIOError
from sqlalchemy import select, update
from sqlalchemy.orm import Session, selectinload

from app.db import get_session
from app.models import Project
from app.raster.ingest import RasterCRSWithoutEPSG, RasterInfo, RasterWithoutCRS, to_cog
from app.raster.tiles import render_tile
from app.storage import ensure_project_dir, project_dir

router = APIRouter(prefix="/projects")
ProjectSession = Annotated[Session, Depends(get_session)]


class ProjectCreate(BaseModel):
    name: str


class DesignVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    version: int
    filename: str
    created_at: datetime
    warnings: list[str]


class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    source: str | None
    state: str
    progress: float
    error: str | None
    epsg: int | None
    bounds_wgs84: list[float] | None
    assets: dict
    designs: list[DesignVersionOut]


def require_project(session: Session, project_id: int) -> Project:
    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(404, "Proyecto no encontrado")
    return project


def copy_upload(upload: UploadFile, destination: Path) -> None:
    with destination.open("wb") as target:
        shutil.copyfileobj(upload.file, target)


def stage_raster(source: Path, destination: Path) -> RasterInfo:
    try:
        return to_cog(source, destination)
    except RasterWithoutCRS as exc:
        raise HTTPException(422, "La ortofoto no tiene sistema de coordenadas") from exc
    except RasterCRSWithoutEPSG as exc:
        raise HTTPException(
            422, "El sistema de coordenadas del ráster no tiene código EPSG"
        ) from exc
    except RasterioIOError as exc:
        raise HTTPException(422, "No se pudo leer el ráster") from exc


def _stage_upload(upload: UploadFile, staging: Path, asset: str) -> RasterInfo:
    source = staging / f"{asset}.source.tif"
    copy_upload(upload, source)
    return stage_raster(source, staging / f"{asset}.tif")


@router.post("", response_model=ProjectOut, status_code=201)
def create_project(body: ProjectCreate, session: ProjectSession) -> Project:
    project = Project(name=body.name)
    session.add(project)
    session.commit()
    return project


@router.get("", response_model=list[ProjectOut])
def list_projects(session: ProjectSession) -> list[Project]:
    query = select(Project).options(selectinload(Project.designs)).order_by(Project.id)
    return list(session.scalars(query))


@router.get("/{project_id}", response_model=ProjectOut)
def read_project(project_id: int, session: ProjectSession) -> Project:
    return require_project(session, project_id)


def _publish_rasters(
    directory: Path, staging: Path, assets: dict[str, bool], rollback: ExitStack
) -> None:
    for asset, present in assets.items():
        filename = f"{asset}.tif"
        destination = directory / filename
        backup = staging / f"{filename}.previous"
        existed = destination.is_file()
        # Keep the current file available until its replacement is ready.
        if existed:
            link(destination, backup)
        if present:
            (staging / filename).replace(destination)
        elif existed:
            destination.unlink()
        if existed:
            rollback.callback(backup.replace, destination)
        elif present:
            rollback.callback(destination.unlink, missing_ok=True)


def publish_project_rasters(
    session: Session,
    project_id: int,
    directory: Path,
    staging: Path,
    assets: dict[str, bool],
    info: RasterInfo,
    source: str,
) -> None:
    with ExitStack() as rollback:
        session.execute(
            update(Project)
            .where(Project.id == project_id)
            .values(
                source=source,
                state="listo",
                progress=1.0,
                error=None,
                epsg=info.epsg,
                bounds_wgs84=list(info.bounds_wgs84),
                assets=assets,
            )
        )
        _publish_rasters(directory, staging, assets, rollback)
        session.commit()
        rollback.pop_all()


@router.post("/{project_id}/ortho", response_model=ProjectOut)
def upload_ortho(
    project_id: int,
    request: Request,
    session: ProjectSession,
    file: Annotated[UploadFile, File()],
    dsm: Annotated[UploadFile | None, File()] = None,
    dtm: Annotated[UploadFile | None, File()] = None,
) -> Project:
    """Carga una ortofoto y elimina los DSM y DTM que se omitan al reemplazarla."""
    project = require_project(session, project_id)
    directory = ensure_project_dir(request.app.state.settings.data_dir, project_id)
    assets = {"ortho": True, "dsm": dsm is not None, "dtm": dtm is not None}

    with TemporaryDirectory(dir=directory) as temp:
        staging = Path(temp)
        info = _stage_upload(file, staging, "ortho")
        if dsm is not None:
            _stage_upload(dsm, staging, "dsm")
        if dtm is not None:
            _stage_upload(dtm, staging, "dtm")

        publish_project_rasters(
            session, project_id, directory, staging, assets, info, source="upload"
        )

    return project


@router.get("/{project_id}/ortho/tiles/{z}/{x}/{y}.png")
def ortho_tile(
    project_id: int, z: int, x: int, y: int, request: Request, session: ProjectSession
) -> Response:
    require_project(session, project_id)
    cog = project_dir(request.app.state.settings.data_dir, project_id) / "ortho.tif"
    if not cog.is_file():
        raise HTTPException(404, "Ortofoto no encontrada")

    tile = render_tile(cog, z, x, y)
    if tile is None:
        return Response(status_code=204)
    return Response(
        tile, media_type="image/png", headers={"Cache-Control": "public, max-age=86400"}
    )
