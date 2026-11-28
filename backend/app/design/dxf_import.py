import argparse
import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

import ezdxf
from ezdxf.colors import aci2rgb, int2rgb
from ezdxf.path import from_hatch, make_path
from pyproj import Transformer
from pyproj.exceptions import ProjError

_CURVE_TYPES = {"LINE", "LWPOLYLINE", "POLYLINE", "ARC", "CIRCLE"}
_FLATTENING_DISTANCE = 0.05
_COVERAGE_LAYER = "L-SPRI-GOLF-COVG"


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


def _block_coverage(entity):
    """Radio y arco de cobertura (capa COVG) de la definición del bloque, con la rotación aplicada."""
    block = entity.doc.blocks.get(entity.dxf.name) if entity.doc else None
    if block is None:
        return {}
    xscale = abs(entity.dxf.get("xscale", 1.0))
    for shape in block:
        if shape.dxf.layer != _COVERAGE_LAYER or shape.dxftype() not in {"ARC", "CIRCLE"}:
            continue
        radius = shape.dxf.radius * xscale
        if not (math.isfinite(radius) and radius > 0):
            continue
        if shape.dxftype() == "ARC":
            span = (shape.dxf.end_angle - shape.dxf.start_angle) % 360
            if span == 0:
                start, end = 0.0, 360.0
            else:
                start = (shape.dxf.start_angle + entity.dxf.rotation) % 360
                end = start + span
        else:
            start, end = 0.0, 360.0
        return {
            "cobertura_radio_m": radius,
            "cobertura_inicio": start,
            "cobertura_fin": end,
        }
    return {}


def _entity_geometry(entity):
    dxftype = entity.dxftype()
    if dxftype in _CURVE_TYPES:
        if dxftype == "POLYLINE" and not (entity.is_2d_polyline or entity.is_3d_polyline):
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
        extra = {
            "bloque": entity.dxf.name,
            "rotacion": entity.dxf.rotation,
            "atributos": {attrib.dxf.tag: attrib.dxf.text for attrib in entity.attribs},
        }
        number = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)"
        match = re.search(rf"-({number})-({number})-{number}-{number}$", entity.dxf.name)
        if match:
            arc, distance = map(float, match.groups())
            if 0 < arc <= 360 and math.isfinite(distance) and distance > 0:
                extra.update(arco_grados=arc, alcance_m=round(distance * 0.3048, 2))
        extra.update(_block_coverage(entity))
        return "Point", "bloque", [entity.dxf.insert], extra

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
        dxftype = entity.dxftype()
        try:
            converted = _entity_geometry(entity)
            if converted is None:
                skipped[dxftype] += 1
                continue
            geometry_type, kind, vertices, extra = converted
            source_coordinates = [(point.x, point.y) for point in vertices]
            try:
                coordinates = [list(transformer.transform(x, y)) for x, y in source_coordinates]
            except ProjError:
                skipped["coordenadas_invalidas"] += 1
                continue
            if not all(math.isfinite(value) for point in coordinates for value in point):
                skipped["coordenadas_invalidas"] += 1
                continue
            if geometry_type == "Polygon" and coordinates and coordinates[0] != coordinates[-1]:
                coordinates.append(coordinates[0])
            if len(coordinates) < {"Point": 1, "LineString": 2, "Polygon": 4}[geometry_type]:
                skipped[dxftype] += 1
                continue

            name = entity.dxf.layer
            handle = entity.dxf.handle
            aci = entity.dxf.color
            true_color = entity.dxf.get("true_color")
            layer_summary = layers.get(name)
            if layer_summary is None:
                layer = doc.layers.get(name) if name in doc.layers else None
                layer_color = (
                    _color(layer.color, layer.dxf.get("true_color")) if layer else _color(7)
                )
                layer_summary = {"nombre": name, "color": layer_color, "n": 0}
            color = (
                layer_summary["color"]
                if true_color is None and aci in (0, 256)
                else _color(aci, true_color)
            )
        # Corrupt entities in real DXF files must not abort the import.
        except Exception:  # noqa: BLE001
            skipped[f"error_{dxftype}"] += 1
            continue

        layers[name] = layer_summary
        layer_summary["n"] += 1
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
                    "handle": handle,
                    **extra,
                },
            }
        )
        counts[kind] += 1

    if not features:
        raise EmptyDesign("El archivo DXF no contiene geometrías compatibles.")

    if skipped["coordenadas_invalidas"]:
        warnings.append("coordenadas_invalidas")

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
