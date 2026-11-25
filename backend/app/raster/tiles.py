from pathlib import Path

from rio_tiler.errors import TileOutsideBounds
from rio_tiler.io import Reader


def render_tile(cog: Path, z: int, x: int, y: int) -> bytes | None:
    with Reader(cog) as reader:
        try:
            tile = reader.tile(x, y, z)
        except TileOutsideBounds:
            return None
        return tile.render(img_format="PNG")
