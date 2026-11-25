import argparse
import json
from collections import Counter
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

import ezdxf
from ezdxf.colors import aci2rgb, int2rgb
from ezdxf.path import from_hatch, make_path
from pyproj import Transformer

_CURVE_TYPES = {"LINE", "LWPOLYLINE", "POLYLINE", "ARC", "CIRCLE"}
_FLATTENING_DISTANCE = 0.05


@dataclass
class ImportResult:
    geojson: dict
    summary: dict
    warnings: list[str]


class EmptyDesign(ValueError):
    """El modelspace no produjo geometrías compatibles."""


def _color(aci, true_color=None):
    if true_color is not None:
        red, green, blue = int2rgb(true_color)
    elif aci == 7:
        return "#ffffff"
    else:
        red, green, blue = aci2rgb(aci)
    return f"#{red:02x}{green:02x}{blue:02x}"


def _ring_area(vertices):
    if not vertices:
        return 0.0
    origin = vertices[0]
    offsets = [point - origin for point in vertices]
    return abs(
        sum(a.x * b.y - b.x * a.y for a, b in pairwise(offsets))
    ) / 2


def _entity_geometry(entity):
    dxftype = entity.dxftype()
    if dxftype in _CURVE_TYPES:
        if dxftype == "POLYLINE" and not entity.is_2d_polyline:
            return None
        closed = (
            dxftype == "CIRCLE"
            or (dxftype == "LWPOLYLINE" and entity.closed)
            or (dxftype == "POLYLINE" and entity.is_closed)
        )
        vertices = list(make_path(entity).flattening(distance=_FLATTENING_DISTANCE))
        if closed:
            return "Polygon", "area", vertices, {}
        return "LineString", "linea", vertices, {}

    if dxftype == "HATCH":
        rings = (
            list(path.flattening(distance=_FLATTENING_DISTANCE))
            for path in from_hatch(entity)
        )
        return "Polygon", "area", max(rings, key=_ring_area, default=[]), {}

    if dxftype == "INSERT":
        return "Point", "bloque", [entity.dxf.insert], {
            "bloque": entity.dxf.name,
            "rotacion": entity.dxf.rotation,
            "atributos": {attrib.dxf.tag: attrib.dxf.text for attrib in entity.attribs},
        }

    if dxftype in {"TEXT", "MTEXT"}:
        label = entity.plain_text() if dxftype == "MTEXT" else entity.dxf.text
        return "Point", "texto", [entity.dxf.insert], {"texto": label}

    return None


def dxf_to_geojson(path: Path, source_epsg: int) -> ImportResult:
    doc = ezdxf.readfile(path)
    transformer = Transformer.from_crs(source_epsg, 4326, always_xy=True)
    warnings = ["unidades"] if doc.header.get("$INSUNITS", 0) not in (0, 6) else []
    counts = Counter()
    skipped = Counter()
    layers = {}
    features = []
    bbox = None

    for entity in doc.modelspace():
        converted = _entity_geometry(entity)
        if converted is None:
            skipped[entity.dxftype()] += 1
            continue

        geometry_type, kind, vertices, extra = converted
        coordinates = [list(transformer.transform(point.x, point.y)) for point in vertices]
        if geometry_type == "Polygon" and coordinates and coordinates[0] != coordinates[-1]:
            coordinates.append(coordinates[0])
        if len(coordinates) < {"Point": 1, "LineString": 2, "Polygon": 4}[geometry_type]:
            skipped[entity.dxftype()] += 1
            continue

        name = entity.dxf.layer
        if name not in layers:
            layer = doc.layers.get(name) if name in doc.layers else None
            layer_color = _color(layer.color, layer.dxf.get("true_color")) if layer else _color(7)
            layers[name] = {"nombre": name, "color": layer_color, "n": 0}
        layer_summary = layers[name]
        layer_summary["n"] += 1

        aci = entity.dxf.color
        true_color = entity.dxf.get("true_color")
        color = (
            layer_summary["color"]
            if true_color is None and aci in (0, 256)
            else _color(aci, true_color)
        )

        for lon, lat in coordinates:
            if bbox is None:
                bbox = [lon, lat, lon, lat]
            else:
                bbox[0] = min(bbox[0], lon)
                bbox[1] = min(bbox[1], lat)
                bbox[2] = max(bbox[2], lon)
                bbox[3] = max(bbox[3], lat)

        if geometry_type == "Point":
            geometry_coordinates = coordinates[0]
        elif geometry_type == "Polygon":
            geometry_coordinates = [coordinates]
        else:
            geometry_coordinates = coordinates

        features.append(
            {
                "type": "Feature",
                "geometry": {"type": geometry_type, "coordinates": geometry_coordinates},
                "properties": {
                    "kind": kind,
                    "capa": name,
                    "color": color,
                    "handle": entity.dxf.handle,
                    **extra,
                },
            }
        )
        counts[kind] += 1

    if not features:
        raise EmptyDesign("El archivo DXF no contiene geometrías compatibles.")

    return ImportResult(
        geojson={"type": "FeatureCollection", "features": features},
        summary={
            "por_tipo": dict(counts),
            "skipped": dict(skipped),
            "capas": [layers[name] for name in sorted(layers)],
            "bbox_wgs84": bbox,
        },
        warnings=warnings,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Importar un diseño DXF a GeoJSON.")
    parser.add_argument("archivo", type=Path)
    parser.add_argument("epsg", type=int)
    args = parser.parse_args()
    result = dxf_to_geojson(args.archivo, args.epsg)
    print(json.dumps({"summary": result.summary, "warnings": result.warnings}, ensure_ascii=False))
