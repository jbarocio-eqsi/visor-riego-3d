from pathlib import Path

import numpy as np
import rasterio
from fastapi.testclient import TestClient
from pytest import fixture
from rasterio.transform import from_origin

from app.config import Settings
from app.main import create_app


@fixture
def client(tmp_path):
    settings = Settings(
        data_dir=tmp_path,
        database_url=f"sqlite:///{(tmp_path / 'visor.db').as_posix()}",
    )
    with TestClient(create_app(settings)) as test_client:
        yield test_client


@fixture
def make_geotiff():
    def factory(
        path: Path,
        epsg=32614,
        origin=(500000, 2000100),
        size=(100, 100),
        pixel=1.0,
        crs=True,
        bands=3,
        dtype="uint8",
        nodata=None,
        crs_value=None,
    ) -> Path:
        width, height = size
        with rasterio.open(
            path,
            "w",
            driver="GTiff",
            width=width,
            height=height,
            count=bands,
            dtype=dtype,
            nodata=nodata,
            photometric="RGB" if bands == 3 else "MINISBLACK",
            transform=from_origin(*origin, pixel, pixel),
            crs=(crs_value or f"EPSG:{epsg}") if crs else None,
        ) as dataset:
            dataset.write(np.zeros((bands, height, width), dtype=dtype))
        return path

    return factory
