from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import JSON, DateTime, ForeignKey, UniqueConstraint, func, select
from sqlalchemy.ext.mutable import MutableDict, MutableList
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    source: Mapped[str | None]
    webodm_project_id: Mapped[int | None]
    webodm_task_id: Mapped[str | None]
    state: Mapped[str] = mapped_column(default="nuevo")
    progress: Mapped[float] = mapped_column(default=0.0)
    error: Mapped[str | None]
    epsg: Mapped[int | None]
    bounds_wgs84: Mapped[list[float] | None] = mapped_column(MutableList.as_mutable(JSON))
    assets: Mapped[dict] = mapped_column(MutableDict.as_mutable(JSON), default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
    designs: Mapped[list[DesignVersion]] = relationship(
        order_by="DesignVersion.version", cascade="all, delete-orphan"
    )



    sprinkler_types: Mapped[list[SprinklerType]] = relationship(cascade="all, delete-orphan")


class SprinklerType(Base):
    __tablename__ = "sprinkler_types"
    __table_args__ = (UniqueConstraint("project_id", "scope", "key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    scope: Mapped[str]
    key: Mapped[str]
    tipo: Mapped[str]

class DesignVersion(Base):
    __tablename__ = "design_versions"
    __table_args__ = (UniqueConstraint("project_id", "version"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    version: Mapped[int]
    filename: Mapped[str]
    source_epsg: Mapped[int]
    base_ref: Mapped[str]
    summary: Mapped[dict] = mapped_column(JSON)
    warnings: Mapped[list] = mapped_column(MutableList.as_mutable(JSON))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )


def next_design_version(session: Session, project_id: int) -> int:
    latest = session.scalar(
        select(func.max(DesignVersion.version)).where(
            DesignVersion.project_id == project_id
        )
    )
    return (latest or 0) + 1
