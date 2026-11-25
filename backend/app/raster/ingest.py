from dataclasses import dataclass
from pathlib import Path

import rasterio
from rasterio.warp import transform_bounds
from rio_cogeo.cogeo import cog_translate
from rio_cogeo.profiles import cog_profiles


@dataclass
class RasterInfo:
    epsg: int
    bounds_wgs84: tuple[float, float, float, float]


class RasterWithoutCRS(ValueError):
    """Raised when the source raster has no coordinate reference system."""


def to_cog(src: Path, dst: Path) -> RasterInfo:
    with rasterio.open(src) as dataset:
        crs = dataset.crs
        if crs is None:
            raise RasterWithoutCRS(f"Raster has no CRS: {src}")

        epsg = crs.to_epsg()
        if epsg is None:
            raise ValueError(f"Raster CRS has no EPSG code: {src}")

        bounds_wgs84 = transform_bounds(crs, "EPSG:4326", *dataset.bounds)

    cog_translate(str(src), str(dst), cog_profiles.get("deflate"))
    return RasterInfo(epsg=epsg, bounds_wgs84=bounds_wgs84)
