import mercantile
import numpy as np
import pytest
import rasterio
from rasterio.io import MemoryFile
from rasterio.transform import from_bounds

from app.raster.terrain import render_terrain_tile


def round_trip(tmp_path, elevations, nodata=None, scale=1.0, offset=0.0):
    path = tmp_path / "dtm.tif"
    bounds = mercantile.xy_bounds(2, 1, 3)
    height, width = elevations.shape
    with rasterio.open(
        path, "w", driver="GTiff", count=1, dtype=elevations.dtype, crs="EPSG:3857",
        width=width, height=height, transform=from_bounds(*bounds, width, height),
        nodata=nodata,
    ) as dst:
        dst.write(elevations, 1)
        dst.scales = (scale,)
        dst.offsets = (offset,)

    png = render_terrain_tile(path, 3, 2, 1)
    with MemoryFile(png) as image, image.open() as src:
        assert (src.driver, src.count, src.width, src.height) == ("PNG", 3, 256, 256)
        red, green, blue = src.read().astype(np.int32)
    return -10000 + (red * 65536 + green * 256 + blue) * 0.1


@pytest.mark.parametrize("dtype", [np.float32, np.int16])
def test_bilinear_ramp(tmp_path, dtype):
    ramp = np.tile(np.linspace(100, 110, 8, dtype=dtype), (8, 1))
    result = round_trip(tmp_path, ramp)
    source_columns = (np.arange(256) + 0.5) / 32 - 0.5
    expected = np.interp(source_columns, np.arange(8), ramp[0])
    np.testing.assert_allclose(result, np.tile(expected, (256, 1)), atol=0.2)


@pytest.mark.parametrize(("offset", "expected"), [(0.0, 123.4), (-100.0, 23.4)])
def test_scaled_int16(tmp_path, offset, expected):
    elevations = np.full((8, 8), 1234, dtype=np.int16)
    result = round_trip(tmp_path, elevations, scale=0.1, offset=offset)
    np.testing.assert_allclose(result, expected, atol=0.05)


def test_nodata_filled_with_valid_mean(tmp_path):
    elevations = np.full((256, 256), -9999.0)
    elevations[:, :64] = -30
    elevations[:, 64:192] = 60
    result = round_trip(tmp_path, elevations, nodata=-9999)
    np.testing.assert_allclose(result[:, :60], -30, atol=0.5)
    np.testing.assert_allclose(result[:, 70:188], 60, atol=0.5)
    np.testing.assert_allclose(result[:, 200:], 30, atol=0.5)


def test_all_nodata_filled_with_zero(tmp_path):
    result = round_trip(tmp_path, np.full((256, 256), np.nan), nodata=np.nan)
    np.testing.assert_allclose(result, 0)


def test_elevations_clipped_to_range(tmp_path):
    elevations = np.full((256, 256), 8000.0)
    elevations[:, :128] = -11000
    result = round_trip(tmp_path, elevations)
    np.testing.assert_allclose(result[:, :128], -10000)
    np.testing.assert_allclose(result[:, 128:], 6553.5)
