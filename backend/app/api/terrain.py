from fastapi import APIRouter, HTTPException, Request, Response

from app.api.projects import ProjectSession, require_project
from app.raster.terrain import render_terrain_tile
from app.storage import project_dir

router = APIRouter(prefix="/projects")


@router.get("/{project_id}/terrain/{z}/{x}/{y}.png")
def terrain_tile(
    project_id: int, z: int, x: int, y: int, request: Request, session: ProjectSession
) -> Response:
    require_project(session, project_id)
    directory = project_dir(request.app.state.settings.data_dir, project_id)
    cog = directory / "dtm.tif"
    if not cog.is_file():
        cog = directory / "dsm.tif"
    if not cog.is_file():
        raise HTTPException(404, "Modelo de elevación no encontrado")

    tile = render_terrain_tile(cog, z, x, y)
    if tile is None:
        raise HTTPException(404, "Tesela fuera de los límites del terreno")
    return Response(
        tile, media_type="image/png", headers={"Cache-Control": "public, max-age=86400"}
    )
