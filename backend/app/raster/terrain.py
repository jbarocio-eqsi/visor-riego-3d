from pathlib import Path

import numpy as np
from rio_tiler.errors import TileOutsideBounds
from rio_tiler.io import Reader
from rio_tiler.utils import render


def render_terrain_tile(cog: Path, z: int, x: int, y: int) -> bytes | None:
    with Reader(cog) as reader:
        scale = reader.dataset.scales[0]
        offset = reader.dataset.offsets[0]
        # Keep fractional elevations during both reprojection and tile resizing.
        integer_band = np.issubdtype(reader.dataset.dtypes[0], np.integer)
        vrt_options = {"dtype": "float32"} if integer_band else None
        try:
            tile = reader.tile(
                x, y, z, indexes=1, tilesize=256,
                resampling_method="bilinear", reproject_method="bilinear",
                vrt_options=vrt_options,
            )
        except TileOutsideBounds:
            return None

    band = tile.array[0]
    heights = band.data.astype(np.float64) * scale + offset
    valid = ~np.ma.getmaskarray(band) & np.isfinite(heights)
    heights[~valid] = heights[valid].mean() if valid.any() else 0.0
    np.clip(heights, -10000, 6553.5, out=heights)
    values = np.rint((heights + 10000) * 10).astype(np.uint32)
    rgb = np.stack((values >> 16, (values >> 8) & 255, values & 255))
    return render(rgb.astype(np.uint8), img_format="PNG")
