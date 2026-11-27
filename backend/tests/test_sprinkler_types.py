from alembic.config import Config
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import Session

from alembic import command
from app.design.dxf_import import dxf_to_geojson
from app.models import Project, SprinklerType


def test_sprinkler_block_properties(tmp_path, make_dxf):
    def build(msp, doc):
        for name in ("SPR-180-76.12-0-1", "SPR-90-10-0-1", "WaterSource-1", "SPR-361-10-0-1"):
            doc.blocks.new(name=name)
            msp.add_blockref(name, (500000, 2000000))

    path = make_dxf(tmp_path / "sprinklers.dxf", build)
    props = [f["properties"] for f in dxf_to_geojson(path, 32614).geojson["features"]]
    assert all(p["handle"] for p in props)
    assert props[0]["arco_grados"] == 180
    assert props[0]["alcance_m"] == 23.2
    assert props[1]["arco_grados"] == 90
    assert all("arco_grados" not in p and "alcance_m" not in p for p in props[2:])


def test_sprinkler_types_api(client):
    project_id = client.post("/api/projects", json={"name": "test"}).json()["id"]
    url = f"/api/projects/{project_id}/sprinkler-types"
    body = {"scope": "bloque", "key": "SPR", "tipo": "rotor"}
    assert client.put(url, json=body).status_code == 200
    body["tipo"] = "goteo"
    assert client.put(url, json=body).json() == body
    assert client.get(url).json() == [body]
    assert client.put(url, json={**body, "tipo": "otro"}).status_code == 422
    assert client.put(url, json={**body, "scope": "otro"}).status_code == 422
    assert client.put("/api/projects/99999/sprinkler-types", json=body).status_code == 404
    assert client.delete(url, params={"scope": "bloque", "key": "SPR"}).status_code == 204
    assert client.delete(url, params={"scope": "bloque", "key": "SPR"}).status_code == 404
    client.put(url, json=body)
    with Session(client.app.state.engine) as session:
        session.delete(session.get(Project, project_id))
        session.commit()
        assert session.scalars(select(SprinklerType)).all() == []


def test_sprinkler_migration(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'migration.db').as_posix()}"
    monkeypatch.setenv("VISOR_DATABASE_URL", url)
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    engine = create_engine(url)
    assert "sprinkler_types" in inspect(engine).get_table_names()
    command.downgrade(config, "-1")
    assert "sprinkler_types" not in inspect(engine).get_table_names()
    engine.dispose()

