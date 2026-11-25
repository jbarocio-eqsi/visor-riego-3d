from collections.abc import Callable
from pathlib import Path

import ezdxf
import numpy as np
import rasterio
from ezdxf.document import Drawing
from ezdxf.layouts import Modelspace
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


@fixture
def make_dxf():
    def factory(
        path: Path,
        build: Callable[[Modelspace, Drawing], None],
        insunits: int = 6,
    ) -> Path:
        doc = ezdxf.new("R2018")
        doc.header["$INSUNITS"] = insunits
        build(doc.modelspace(), doc)
        doc.saveas(path)
        return path

    return factory
