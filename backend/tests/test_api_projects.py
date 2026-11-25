from hashlib import sha256

import mercantile
from rio_cogeo.cogeo import cog_validate


def test_create_and_read_project(client):
    response = client.post("/api/projects", json={"name": "Parcela"})
    assert response.status_code == 201

    project = response.json()
    assert project == {
        "id": project["id"],
        "name": "Parcela",
        "source": None,
        "state": "nuevo",
        "progress": 0.0,
        "error": None,
        "epsg": None,
        "bounds_wgs84": None,
        "assets": {},
        "designs": [],
    }
    assert client.get("/api/projects").json() == [project]
    assert client.get(f"/api/projects/{project['id']}").json() == project

    missing = client.get("/api/projects/999")
    assert missing.status_code == 404
    assert missing.json() == {"detail": "Proyecto no encontrado"}


def test_upload_ortho_with_optional_surfaces(client, tmp_path, make_geotiff):
    project = client.post("/api/projects", json={"name": "Parcela"}).json()
    url = f"/api/projects/{project['id']}/ortho"
    ortho = make_geotiff(tmp_path / "input.tif")
    dsm = make_geotiff(tmp_path / "surface.tif", bands=1)
    dtm = make_geotiff(tmp_path / "terrain.tif", bands=1)
    with (
        ortho.open("rb") as ortho_file,
        dsm.open("rb") as dsm_file,
        dtm.open("rb") as dtm_file,
    ):
        response = client.post(
            url, files={"file": ortho_file, "dsm": dsm_file, "dtm": dtm_file}
        )

    assert response.status_code == 200
    uploaded = response.json()
    assert uploaded["source"] == "upload"
    assert uploaded["state"] == "listo"
    assert uploaded["epsg"] == 32614
    assert uploaded["assets"] == {"ortho": True, "dsm": True, "dtm": True}
    directory = tmp_path / "projects" / str(project["id"])
    assert (directory / "ortho.tif").is_file()
    assert cog_validate(directory / "dsm.tif")[0] is True
    assert cog_validate(directory / "dtm.tif")[0] is True


def test_upload_without_crs_preserves_project_and_ortho(client, tmp_path, make_geotiff):
    project = client.post("/api/projects", json={"name": "Parcela"}).json()
    url = f"/api/projects/{project['id']}"
    no_crs = make_geotiff(tmp_path / "no-crs.tif", crs=False)
    directory = tmp_path / "projects" / str(project["id"])
    with no_crs.open("rb") as source:
        response = client.post(f"{url}/ortho", files={"file": source})

    assert response.status_code == 422
    assert response.json() == {"detail": "La ortofoto no tiene sistema de coordenadas"}
    assert client.get(url).json() == project
    assert list(directory.glob("*.tif")) == []

    with make_geotiff(tmp_path / "valid.tif").open("rb") as source:
        uploaded = client.post(f"{url}/ortho", files={"file": source}).json()
    original = (directory / "ortho.tif").read_bytes()
    with no_crs.open("rb") as source:
        response = client.post(f"{url}/ortho", files={"file": source})

    assert response.status_code == 422
    assert client.get(url).json() == uploaded
    assert (directory / "ortho.tif").read_bytes() == original
    assert list(directory.glob("*.tif")) == [directory / "ortho.tif"]


def test_upload_invalid_dsm_rejected(client, tmp_path, make_geotiff):
    project = client.post("/api/projects", json={"name": "Parcela"}).json()
    url = f"/api/projects/{project['id']}"
    ortho = make_geotiff(tmp_path / "input.tif")
    with ortho.open("rb") as source:
        response = client.post(
            f"{url}/ortho", files={"file": source, "dsm": ("invalid.tif", b"invalid")}
        )

    assert response.status_code == 422
    assert response.json() == {"detail": "No se pudo leer el ráster"}
    assert client.get(url).json() == project
    directory = tmp_path / "projects" / str(project["id"])
    assert not (directory / "ortho.tif").exists()
    assert not (directory / "dsm.tif").exists()


def test_replacement_upload_clears_omitted_surfaces(client, tmp_path, make_geotiff):
    project = client.post("/api/projects", json={"name": "Parcela"}).json()
    url = f"/api/projects/{project['id']}/ortho"
    ortho = make_geotiff(tmp_path / "input.tif")
    dsm = make_geotiff(tmp_path / "surface.tif", bands=1)
    dtm = make_geotiff(tmp_path / "terrain.tif", bands=1)
    with ortho.open("rb") as source, dsm.open("rb") as surface, dtm.open("rb") as terrain:
        response = client.post(url, files={"file": source, "dsm": surface, "dtm": terrain})

    assert response.status_code == 200
    assert response.json()["assets"] == {"ortho": True, "dsm": True, "dtm": True}
    directory = tmp_path / "projects" / str(project["id"])
    assert (directory / "dsm.tif").is_file()
    assert (directory / "dtm.tif").is_file()

    with ortho.open("rb") as source:
        response = client.post(url, files={"file": source})

    assert response.status_code == 200
    assert response.json()["assets"] == {"ortho": True, "dsm": False, "dtm": False}
    assert (directory / "ortho.tif").is_file()
    assert not (directory / "dsm.tif").exists()
    assert not (directory / "dtm.tif").exists()


def test_failed_replacement_keeps_previous_files(client, tmp_path, make_geotiff):
    project = client.post("/api/projects", json={"name": "Parcela"}).json()
    url = f"/api/projects/{project['id']}"
    ortho = make_geotiff(tmp_path / "input.tif")
    dsm = make_geotiff(tmp_path / "surface.tif", bands=1)
    with ortho.open("rb") as source, dsm.open("rb") as surface:
        response = client.post(f"{url}/ortho", files={"file": source, "dsm": surface})

    assert response.status_code == 200
    uploaded = response.json()
    assert uploaded["assets"] == {"ortho": True, "dsm": True, "dtm": False}
    directory = tmp_path / "projects" / str(project["id"])
    ortho_digest = sha256((directory / "ortho.tif").read_bytes()).hexdigest()
    dsm_bytes = (directory / "dsm.tif").read_bytes()
    replacement = make_geotiff(tmp_path / "replacement.tif", origin=(500100, 2000100))
    with replacement.open("rb") as source:
        response = client.post(
            f"{url}/ortho", files={"file": source, "dtm": ("invalid.tif", b"invalid")}
        )

    assert response.status_code == 422
    assert response.json() == {"detail": "No se pudo leer el ráster"}
    assert client.get(url).json() == uploaded
    assert sha256((directory / "ortho.tif").read_bytes()).hexdigest() == ortho_digest
    assert (directory / "dsm.tif").read_bytes() == dsm_bytes
    assert not (directory / "dtm.tif").exists()


def test_ortho_tiles_inside_and_outside(client, tmp_path, make_geotiff):
    project = client.post("/api/projects", json={"name": "Parcela"}).json()
    url = f"/api/projects/{project['id']}/ortho"
    outside = mercantile.tile(0, 0, 18)
    outside_url = f"{url}/tiles/{outside.z}/{outside.x}/{outside.y}.png"
    assert client.get(outside_url).status_code == 404

    with make_geotiff(tmp_path / "ortho.tif").open("rb") as source:
        uploaded = client.post(url, files={"file": source}).json()
    west, south, east, north = uploaded["bounds_wgs84"]
    inside = mercantile.tile((west + east) / 2, (south + north) / 2, 18)
    response = client.get(f"{url}/tiles/{inside.z}/{inside.x}/{inside.y}.png")

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.headers["cache-control"] == "public, max-age=86400"
    assert response.content.startswith(b"\x89PNG")
    response = client.get(outside_url)
    assert response.status_code == 204
    assert response.content == b""
