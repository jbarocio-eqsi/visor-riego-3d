import mercantile
import pytest

from app.raster.ingest import to_cog
from app.raster.tiles import render_tile


@pytest.fixture
def cog_and_bounds(tmp_path, make_geotiff):
    source = make_geotiff(tmp_path / "source.tif")
    cog = tmp_path / "cog.tif"
    info = to_cog(source, cog)
    return cog, info.bounds_wgs84


def test_tile_inside_returns_png(cog_and_bounds):
    cog, (west, south, east, north) = cog_and_bounds
    tile = mercantile.tile((west + east) / 2, (south + north) / 2, 18)

    result = render_tile(cog, tile.z, tile.x, tile.y)

    assert isinstance(result, bytes)
    assert result.startswith(b"\x89PNG")


def test_tile_outside_returns_none(cog_and_bounds):
    cog, _ = cog_and_bounds
    tile = mercantile.tile(0, 0, 18)

    assert render_tile(cog, tile.z, tile.x, tile.y) is None
