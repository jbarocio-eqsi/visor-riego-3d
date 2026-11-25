from datetime import datetime
from hashlib import sha256

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api import designs
from app.models import DesignVersion


def add_line(modelspace, _):
    modelspace.add_line((500010, 2000010), (500020, 2000020))


@pytest.fixture
def ready_project_url(client, tmp_path, make_geotiff):
    project = client.post("/api/projects", json={"name": "Parcela"}).json()
    url = f"/api/projects/{project['id']}"
    with make_geotiff(tmp_path / "input.tif").open("rb") as source:
        response = client.post(f"{url}/ortho", files={"file": source})
    assert response.status_code == 200
    return url


def test_import_design_versions_and_fetch_geojson(client, ready_project_url, tmp_path, make_dxf):
    def add_text(modelspace, _):
        modelspace.add_text("Diseño", dxfattribs={"insert": (500015, 2000015)})

    url = f"{ready_project_url}/designs"
    assert client.get(f"{url}/latest.geojson").status_code == 404
    first = make_dxf(tmp_path / "first.dxf", add_line)
    second = make_dxf(tmp_path / "second.dxf", add_text)
    with first.open("rb") as source:
        response = client.post(url, files={"file": source})
    assert response.status_code == 201
    assert response.json()["version"] == 1
    with second.open("rb") as source:
        response = client.post(url, files={"file": source}, data={"epsg": "32614"})
    assert response.status_code == 201
    assert response.json()["version"] == 2

    latest = client.get(f"{url}/latest.geojson")
    assert latest.status_code == 200
    assert latest.json() == client.get(f"{url}/2.geojson").json()
    assert latest.json()["features"][0]["properties"]["texto"] == "Diseño"
    assert client.get(f"{url}/1.geojson").json()["features"][0]["geometry"]["type"] == "LineString"
    assert client.get(f"{url}/3.geojson").status_code == 404

    project = client.get(ready_project_url).json()
    assert [design["version"] for design in project["designs"]] == [1, 2]
    assert [design["filename"] for design in project["designs"]] == ["first.dxf", "second.dxf"]
    for design in project["designs"]:
        assert datetime.fromisoformat(design["created_at"])
    directory = tmp_path / "projects" / str(project["id"])
    assert (directory / "designs" / "v2.dxf").read_bytes() == second.read_bytes()
    assert "Diseño" in (directory / "designs" / "v2.geojson").read_text(encoding="utf-8")
    with Session(client.app.state.engine) as session:
        design = session.scalars(
            select(DesignVersion).filter_by(project_id=project["id"], version=1)
        ).one()
        digest = sha256((directory / "ortho.tif").read_bytes()).hexdigest()
        assert design.base_ref == f"upload:{digest}"


def test_design_import_integrity_error_returns_409(
    client, ready_project_url, tmp_path, make_dxf, monkeypatch
):
    url = f"{ready_project_url}/designs"
    first = make_dxf(tmp_path / "first.dxf", add_line)
    with first.open("rb") as source:
        response = client.post(url, files={"file": source})

    assert response.status_code == 201
    version = response.json()["version"]
    project = client.get(ready_project_url).json()
    directory = tmp_path / "projects" / str(project["id"]) / "designs"
    original = {path.name: path.read_bytes() for path in directory.iterdir()}
    assert set(original) == {f"v{version}.dxf", f"v{version}.geojson"}

    monkeypatch.setattr(designs, "next_design_version", lambda _session, _project_id: version)
    second = make_dxf(tmp_path / "second.dxf", add_line)
    with second.open("rb") as source:
        response = client.post(url, files={"file": source})

    assert response.status_code == 409
    assert response.json() == {"detail": "Otra importación está en curso, reintenta"}
    assert client.get(ready_project_url).json() == project
    assert {path.name: path.read_bytes() for path in directory.iterdir()} == original


def test_import_design_outside_ortho(client, ready_project_url, tmp_path, make_dxf):
    def add_outside_line(modelspace, _):
        modelspace.add_line((550000, 2000000), (550010, 2000010))

    design = make_dxf(tmp_path / "outside.dxf", add_outside_line, insunits=1)
    with design.open("rb") as source:
        response = client.post(f"{ready_project_url}/designs", files={"file": source})

    assert response.status_code == 201
    assert response.json()["warnings"] == ["unidades", "fuera_de_ortofoto"]


def test_reject_empty_design(client, ready_project_url, tmp_path, make_dxf):
    design = make_dxf(tmp_path / "empty.dxf", lambda _modelspace, _doc: None)
    with design.open("rb") as source:
        response = client.post(f"{ready_project_url}/designs", files={"file": source})

    assert response.status_code == 422
    assert response.json() == {"detail": "El DXF no contiene entidades soportadas"}


def test_reject_unreadable_design(client, ready_project_url):
    response = client.post(
        f"{ready_project_url}/designs", files={"file": ("unreadable.dxf", b"not a DXF")}
    )

    assert response.status_code == 422
    assert response.json() == {"detail": "No se pudo leer el DXF"}


def test_reject_design_before_ortho(client, tmp_path, make_dxf):
    project = client.post("/api/projects", json={"name": "Parcela"}).json()
    design = make_dxf(tmp_path / "design.dxf", add_line)
    with design.open("rb") as source:
        response = client.post(f"/api/projects/{project['id']}/designs", files={"file": source})

    assert response.status_code == 409
    assert response.json() == {"detail": "Primero carga la ortofoto del proyecto"}
