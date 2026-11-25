import pytest
import rasterio
from rio_cogeo.cogeo import cog_validate

from app.raster.ingest import RasterCRSWithoutEPSG, RasterWithoutCRS, to_cog


def test_to_cog_returns_epsg_and_bounds(tmp_path, make_geotiff):
    src = make_geotiff(tmp_path / "source.tif")

    info = to_cog(src, tmp_path / "output.tif")

    assert info.epsg == 32614
    west, south, east, north = info.bounds_wgs84
    assert west == pytest.approx(-99.0, abs=1e-6)
    assert east == pytest.approx(-98.999, abs=1e-3)
    assert south < north


def test_to_cog_output_is_valid_cog(tmp_path, make_geotiff):
    src = make_geotiff(tmp_path / "source.tif")
    dst = tmp_path / "output.tif"

    to_cog(src, dst)

    assert cog_validate(dst)[0] is True


def test_raster_without_crs_raises(tmp_path, make_geotiff):
    src = make_geotiff(tmp_path / "source.tif", crs=False)

    with pytest.raises(RasterWithoutCRS):
        to_cog(src, tmp_path / "output.tif")


def test_crs_without_epsg_raises(tmp_path, make_geotiff):
    src = make_geotiff(
        tmp_path / "source.tif",
        crs_value=(
            "+proj=tmerc +lat_0=0 +lon_0=-99.3 +k=0.9996 "
            "+x_0=500000 +y_0=0 +ellps=GRS80 +units=m +no_defs"
        ),
    )
    with pytest.raises(RasterCRSWithoutEPSG):
        to_cog(src, tmp_path / "output.tif")


def test_float32_dsm_keeps_nodata(tmp_path, make_geotiff):
    src = make_geotiff(
        tmp_path / "source.tif", bands=1, dtype="float32", nodata=-9999
    )
    dst = tmp_path / "output.tif"
    to_cog(src, dst)

    with rasterio.open(dst) as dataset:
        assert dataset.count == 1
        assert dataset.dtypes == ("float32",)
        assert dataset.nodata == -9999
    assert cog_validate(dst)[0] is True
