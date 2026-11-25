import mercantile
import numpy as np
import pytest
import rasterio
from rasterio.io import MemoryFile

from app.storage import ensure_project_dir


@pytest.fixture
def project_id(client):
    return client.post("/api/projects", json={"name": "Parcela"}).json()["id"]


@pytest.mark.parametrize("with_dtm, expected", [(True, 100), (False, 240)])
def test_terrain_source(client, project_id, tmp_path, make_geotiff, with_dtm, expected):
    directory = ensure_project_dir(tmp_path, project_id)
    bounds = mercantile.xy_bounds(2, 1, 3)
    sources = {"dsm.tif": 240}
    if with_dtm:
        sources["dtm.tif"] = 100
    for name, height in sources.items():
        path = make_geotiff(
            directory / name, bands=1, epsg=3857, size=(256, 256),
            origin=(bounds.left, bounds.top), pixel=(bounds.right - bounds.left) / 256,
        )
        with rasterio.open(path, "r+") as dst:
            dst.write(np.full((256, 256), height, dtype="uint8"), 1)

    response = client.get(f"/api/projects/{project_id}/terrain/3/2/1.png")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.headers["cache-control"] == "public, max-age=86400"
    with MemoryFile(response.content) as image, image.open() as src:
        red, green, blue = src.read().astype(np.int32)
        np.testing.assert_array_equal(red * 65536 + green * 256 + blue, (expected + 10000) * 10)

    assert client.get(f"/api/projects/{project_id}/terrain/3/6/1.png").status_code == 404


def test_missing_terrain(client, project_id):
    assert client.get(f"/api/projects/{project_id}/terrain/3/2/1.png").status_code == 404


def test_missing_project(client):
    response = client.get("/api/projects/999/terrain/3/2/1.png")
    assert response.status_code == 404
    assert response.json() == {"detail": "Proyecto no encontrado"}
