from typing import Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from app.api.projects import ProjectSession, require_project
from app.models import SprinklerType

Scope = Literal["bloque", "individual"]
Tipo = Literal["rotor", "aspersor", "boquilla_rotativa", "inundador", "goteo"]
router = APIRouter(prefix="/projects/{project_id}/sprinkler-types")


class SprinklerTypeBody(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    scope: Scope
    key: str
    tipo: Tipo


@router.get("", response_model=list[SprinklerTypeBody])
def list_types(project_id: int, session: ProjectSession) -> list[SprinklerType]:
    require_project(session, project_id)
    return list(session.scalars(select(SprinklerType).where(SprinklerType.project_id == project_id)))


@router.put("", response_model=SprinklerTypeBody)
def put_type(project_id: int, body: SprinklerTypeBody, session: ProjectSession) -> SprinklerType:
    require_project(session, project_id)
    item = session.scalar(select(SprinklerType).where(
        SprinklerType.project_id == project_id,
        SprinklerType.scope == body.scope,
        SprinklerType.key == body.key,
    ))
    if item is None:
        item = SprinklerType(project_id=project_id, **body.model_dump())
        session.add(item)
    else:
        item.tipo = body.tipo
    session.commit()
    session.refresh(item)
    return item


@router.delete("", status_code=204)
def delete_type(project_id: int, scope: Scope, key: str, session: ProjectSession) -> Response:
    require_project(session, project_id)
    item = session.scalar(select(SprinklerType).where(
        SprinklerType.project_id == project_id,
        SprinklerType.scope == scope,
        SprinklerType.key == key,
    ))
    if item is None:
        raise HTTPException(404, "Asignación no encontrada")
    session.delete(item)
    session.commit()
    return Response(status_code=204)
