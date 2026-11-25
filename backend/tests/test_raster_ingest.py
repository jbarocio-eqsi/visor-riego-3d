import pytest
from rio_cogeo.cogeo import cog_validate

from app.raster.ingest import RasterWithoutCRS, to_cog


def test_to_cog_returns_epsg_and_bounds(tmp_path, make_geotiff):
    src = make_geotiff(tmp_path / "source.tif")

    info = to_cog(src, tmp_path / "output.tif")

    assert info.epsg == 32614
    west, south, _, north = info.bounds_wgs84
    assert west == pytest.approx(-99.0, abs=1e-6)
    assert north > south


def test_to_cog_output_is_valid_cog(tmp_path, make_geotiff):
    src = make_geotiff(tmp_path / "source.tif")
    dst = tmp_path / "output.tif"

    to_cog(src, dst)

    assert cog_validate(dst)[0] is True


def test_raster_without_crs_raises(tmp_path, make_geotiff):
    src = make_geotiff(tmp_path / "source.tif", crs=False)

    with pytest.raises(RasterWithoutCRS):
        to_cog(src, tmp_path / "output.tif")
