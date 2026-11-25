import json
from contextlib import ExitStack
from hashlib import file_digest
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated

from ezdxf.lldxf.const import DXFError
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from pyproj.exceptions import CRSError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.projects import ProjectSession, copy_upload, require_project
from app.design.dxf_import import EmptyDesign, dxf_to_geojson
from app.models import DesignVersion, next_design_version
from app.storage import ensure_project_dir, project_dir

router = APIRouter(prefix="/projects/{project_id}/designs")


class DesignImportOut(BaseModel):
    version: int
    summary: dict
    warnings: list[str]


def _outside_bounds(design: list[float], ortho: list[float]) -> bool:
    west, south, east, north = design
    base_west, base_south, base_east, base_north = ortho
    return east < base_west or north < base_south or west > base_east or south > base_north


@router.post("", status_code=201)
def import_design(
    project_id: int,
    request: Request,
    session: ProjectSession,
    file: Annotated[UploadFile, File()],
    epsg: Annotated[int | None, Form()] = None,
) -> DesignImportOut:
    project = require_project(session, project_id)
    data_dir = request.app.state.settings.data_dir
    ortho = project_dir(data_dir, project_id) / "ortho.tif"
    if project.epsg is None or not ortho.is_file():
        raise HTTPException(409, "Primero carga la ortofoto del proyecto")

    filename = Path(file.filename or "").name
    if Path(filename).suffix.lower() != ".dxf":
        raise HTTPException(422, "No se pudo leer el DXF")
    if project.source == "webodm":
        base_ref = f"webodm:{project.webodm_task_id}"
    else:
        with ortho.open("rb") as source:
            base_ref = f"upload:{file_digest(source, 'sha256').hexdigest()}"

    source_epsg = project.epsg if epsg is None else epsg
    directory = ensure_project_dir(data_dir, project_id) / "designs"
    with TemporaryDirectory(dir=directory) as temp, ExitStack() as rollback:
        staging = Path(temp)
        dxf = staging / "source.dxf"
        geojson = staging / "design.geojson"
        try:
            copy_upload(file, dxf)
            result = dxf_to_geojson(dxf, source_epsg)
        except EmptyDesign as exc:
            raise HTTPException(422, "El DXF no contiene entidades soportadas") from exc
        except (DXFError, OSError) as exc:
            raise HTTPException(422, "No se pudo leer el DXF") from exc
        except CRSError as exc:
            raise HTTPException(422, "El código EPSG no es válido") from exc

        if project.bounds_wgs84 is not None and _outside_bounds(
            result.summary["bbox_wgs84"], project.bounds_wgs84
        ):
            result.warnings.append("fuera_de_ortofoto")
        geojson.write_text(json.dumps(result.geojson, ensure_ascii=False), encoding="utf-8")

        version = next_design_version(session, project_id)
        session.add(
            DesignVersion(
                project_id=project_id,
                version=version,
                filename=filename,
                source_epsg=source_epsg,
                base_ref=base_ref,
                summary=result.summary,
                warnings=result.warnings,
            )
        )
        try:
            session.flush()
        except IntegrityError as exc:
            session.rollback()
            raise HTTPException(409, "Otra importación está en curso, reintenta") from exc

        for staged, extension in ((dxf, "dxf"), (geojson, "geojson")):
            target = directory / f"v{version}.{extension}"
            staged.replace(target)
            rollback.callback(target.unlink, missing_ok=True)
        session.commit()
        rollback.pop_all()

    return DesignImportOut(version=version, summary=result.summary, warnings=result.warnings)


def _geojson_response(request: Request, project_id: int, version: int) -> FileResponse:
    directory = project_dir(request.app.state.settings.data_dir, project_id)
    path = directory / "designs" / f"v{version}.geojson"
    if not path.is_file():
        raise HTTPException(404, "Diseño no encontrado")
    return FileResponse(path, media_type="application/geo+json")


@router.get("/latest.geojson")
def latest_design(project_id: int, request: Request, session: ProjectSession) -> FileResponse:
    require_project(session, project_id)
    query = (
        select(DesignVersion.version)
        .where(DesignVersion.project_id == project_id)
        .order_by(DesignVersion.version.desc())
        .limit(1)
    )
    version = session.scalar(query)
    if version is None:
        raise HTTPException(404, "Diseño no encontrado")
    return _geojson_response(request, project_id, version)


@router.get("/{version}.geojson")
def read_design(
    project_id: int, version: int, request: Request, session: ProjectSession
) -> FileResponse:
    require_project(session, project_id)
    query = select(DesignVersion.id).filter_by(project_id=project_id, version=version)
    if session.scalar(query) is None:
        raise HTTPException(404, "Diseño no encontrado")
    return _geojson_response(request, project_id, version)
