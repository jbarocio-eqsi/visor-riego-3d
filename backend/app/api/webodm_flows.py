import json
import logging
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from errno import EEXIST, ENOTEMPTY
from os.path import normcase
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import update
from starlette.datastructures import FormData, UploadFile

from app.api.projects import (
    ProjectOut,
    ProjectSession,
    copy_upload,
    publish_project_rasters,
    require_project,
    stage_raster,
)
from app.models import Project
from app.storage import project_dir
from app.webodm.client import FULL_TASK_OPTIONS, TaskStatus, WebODMClient, WebODMError

ASSET_NAMES = {"ortho": "orthophoto.tif", "dsm": "dsm.tif", "dtm": "dtm.tif"}
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".tif", ".tiff", ".png"}

router = APIRouter()


class WebODMTaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str | None
    status: TaskStatus | None
    images_count: int


class WebODMProjectOut(BaseModel):
    id: int
    name: str
    tasks: list[WebODMTaskOut]


class LinkTask(BaseModel):
    webodm_project_id: int
    webodm_task_id: str


def get_webodm_client(request: Request) -> Iterator[WebODMClient]:
    settings = request.app.state.settings
    client = WebODMClient(
        settings.webodm_url, settings.webodm_username, settings.webodm_password
    )
    try:
        yield client
    finally:
        client.close()


WebODM = Annotated[WebODMClient, Depends(get_webodm_client)]


@contextmanager
def _webodm_errors() -> Iterator[None]:
    try:
        yield
    except (httpx.HTTPError, json.JSONDecodeError) as exc:
        raise HTTPException(502, "No se pudo conectar con WebODM") from exc
    except WebODMError as exc:
        message = str(exc)
        logging.getLogger(__name__).warning("WebODM respondió con un error: %s", message)
        raise HTTPException(502, f"WebODM respondió con un error: {message[:200]}") from exc


@contextmanager
def _flight_uploads(directory: Path) -> Iterator[Path]:
    uploads = directory / "uploads"
    while True:
        uploads.mkdir(parents=True, exist_ok=True)
        try:
            batch = TemporaryDirectory(dir=uploads)
        except FileNotFoundError:
            # A concurrent request may remove the empty parent before allocation.
            continue
        break

    try:
        with batch as temp:
            yield Path(temp)
    finally:
        try:
            uploads.rmdir()
        except FileNotFoundError:
            pass
        except OSError as exc:
            if exc.errno not in {EEXIST, ENOTEMPTY}:
                raise


@router.get("/webodm/projects", response_model=list[WebODMProjectOut])
def list_webodm_projects(client: WebODM) -> list[WebODMProjectOut]:
    with _webodm_errors():
        return [
            WebODMProjectOut(
                id=project["id"],
                name=project["name"],
                tasks=[
                    WebODMTaskOut.model_validate(task)
                    for task in client.list_tasks(project["id"])
                ],
            )
            for project in client.list_projects()
        ]


async def _flight_form(request: Request) -> AsyncIterator[FormData]:
    async with request.form(max_files=5000) as form:
        yield form


@router.post(
    "/projects/{project_id}/flight",
    response_model=ProjectOut,
    openapi_extra={
        "requestBody": {
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["images"],
                        "properties": {
                            "images": {
                                "type": "array",
                                "items": {"type": "string", "format": "binary"},
                            },
                            "gcp": {"type": "string", "format": "binary"},
                        },
                    },
                },
            },
        },
    },
)
def start_flight(
    project_id: int,
    request: Request,
    session: ProjectSession,
    client: WebODM,
    form: Annotated[FormData, Depends(_flight_form)],
) -> Project:
    project = require_project(session, project_id)
    if project.state == "procesando":
        raise HTTPException(409, "El proyecto ya se está procesando")
    images = form.getlist("images")
    if len(images) < 2:
        raise HTTPException(422, "Sube al menos 2 imágenes")

    named_images: list[tuple[str, UploadFile]] = []
    names: set[str] = set()
    for image in images:
        if not isinstance(image, UploadFile):
            raise HTTPException(422, "Nombre de imagen no válido: ")
        name = Path((image.filename or "").replace("\\", "/")).name
        if not name or "\x00" in name or ":" in name:
            raise HTTPException(422, f"Nombre de imagen no válido: {name}")
        if Path(name).suffix.lower() not in IMAGE_EXTENSIONS:
            raise HTTPException(422, f"Extensión de imagen no permitida: {name}")
        name_key = normcase(name)
        if name_key in names:
            raise HTTPException(422, f"Imagen duplicada: {name}")
        names.add(name_key)
        named_images.append((name, image))

    gcp = form.get("gcp")
    if gcp is not None and not isinstance(gcp, UploadFile):
        raise HTTPException(422, "El GCP debe ser un archivo")

    directory = project_dir(request.app.state.settings.data_dir, project_id)
    with _flight_uploads(directory) as uploads, _webodm_errors():
        paths = []
        for name, image in named_images:
            path = uploads / name
            copy_upload(image, path)
            paths.append(path)

        gcp_path = None
        if gcp is not None:
            gcp_path = uploads / "gcp_list.txt"
            copy_upload(gcp, gcp_path)

        remote_id = project.webodm_project_id
        if remote_id is None:
            remote_id = client.create_project(project.name)
            project.webodm_project_id = remote_id
            session.commit()
        task_id = client.create_task(remote_id, paths, FULL_TASK_OPTIONS, gcp=gcp_path)

    session.execute(
        update(Project)
        .where(Project.id == project_id)
        .values(
            webodm_project_id=remote_id,
            webodm_task_id=task_id,
            source="webodm",
            state="procesando",
            progress=0.0,
            error=None,
        )
    )
    session.commit()
    return project


def _sync_project(
    project: Project,
    session: ProjectSession,
    client: WebODM,
    directory: Path,
) -> Project:
    if project.state == "listo":
        return project

    remote_id = project.webodm_project_id
    task_id = project.webodm_task_id
    if remote_id is None or task_id is None:
        raise HTTPException(409, "El proyecto no tiene una tarea de WebODM vinculada")

    with _webodm_errors():
        task = client.get_task(remote_id, task_id)
        if (
            task.status == TaskStatus.COMPLETED
            and ASSET_NAMES["ortho"] in task.available_assets
        ):
            directory.mkdir(parents=True, exist_ok=True)
            assets = {
                asset: filename in task.available_assets
                for asset, filename in ASSET_NAMES.items()
            }
            with TemporaryDirectory(dir=directory) as temp:
                staging = Path(temp)
                rasters = {}
                for asset, filename in ASSET_NAMES.items():
                    if assets[asset]:
                        source = client.download_asset(
                            remote_id, task_id, filename, staging / f"{asset}.download.tif"
                        )
                        try:
                            rasters[asset] = stage_raster(source, staging / f"{asset}.tif")
                        except HTTPException as exc:
                            if exc.status_code != 422:
                                raise
                            project.state = "error"
                            project.error = exc.detail
                            session.commit()
                            return project
                publish_project_rasters(
                    session,
                    project.id,
                    directory,
                    staging,
                    assets,
                    rasters["ortho"],
                    source="webodm",
                )
            return project

    if task.status == TaskStatus.COMPLETED:
        project.state = "error"
        project.error = "La tarea no generó ortofoto"
    elif task.status in {TaskStatus.FAILED, TaskStatus.CANCELED}:
        project.state = "error"
        project.error = task.last_error or "Procesamiento cancelado"
    else:
        project.state = "procesando"
        project.progress = task.running_progress
        project.error = None

    session.commit()
    return project


@router.post("/projects/{project_id}/link", response_model=ProjectOut)
def link_flight(
    project_id: int,
    body: LinkTask,
    request: Request,
    session: ProjectSession,
    client: WebODM,
) -> Project:
    project = require_project(session, project_id)
    if (
        project.source != "webodm"
        or project.webodm_project_id != body.webodm_project_id
        or project.webodm_task_id != body.webodm_task_id
    ):
        project.webodm_project_id = body.webodm_project_id
        project.webodm_task_id = body.webodm_task_id
        project.source = "webodm"
        project.state = "procesando"
        project.progress = 0.0
        project.error = None

    directory = project_dir(request.app.state.settings.data_dir, project_id)
    return _sync_project(project, session, client, directory)


@router.post("/projects/{project_id}/sync", response_model=ProjectOut)
def sync_flight(
    project_id: int,
    request: Request,
    session: ProjectSession,
    client: WebODM,
) -> Project:
    project = require_project(session, project_id)
    directory = project_dir(request.app.state.settings.data_dir, project_id)
    return _sync_project(project, session, client, directory)
