import json

import pytest

from app.design import dxf_import
from app.design.dxf_import import EmptyDesign, dxf_to_geojson


def _line(msp, layer="0"):
    msp.add_line((500000, 2000000), (500000, 2000100), dxfattribs={"layer": layer})


def test_line_on_central_meridian(tmp_path, make_dxf):
    path = make_dxf(tmp_path / "line.dxf", lambda msp, doc: _line(msp))
    geometry = dxf_to_geojson(path, 32614).geojson["features"][0]["geometry"]
    assert geometry["type"] == "LineString"
    assert [p[0] for p in geometry["coordinates"]] == pytest.approx(
        [-99.0, -99.0], abs=1e-9, rel=0
    )


def test_closed_polyline_is_polygon(tmp_path, make_dxf):
    def build(msp, doc):
        msp.add_lwpolyline(
            [(500000, 2000000), (500100, 2000000), (500100, 2000100), (500000, 2000100)],
            close=True,
        )

    path = make_dxf(tmp_path / "polygon.dxf", build)
    feature = dxf_to_geojson(path, 32614).geojson["features"][0]
    assert feature["geometry"]["type"] == "Polygon"
    assert feature["properties"]["kind"] == "area"
    ring = feature["geometry"]["coordinates"][0]
    assert len(ring) == 5
    assert ring[0] == ring[-1]


def test_3d_polyline_flattened(tmp_path, make_dxf):
    def build(msp, doc):
        points = [(500000, 2000000, 10), (500100, 2000000, 20), (500100, 2000100, 30)]
        msp.add_polyline3d(points)
        msp.add_polyline3d(points, close=True)

    path = make_dxf(tmp_path / "polyline3d.dxf", build)
    result = dxf_to_geojson(path, 32614)
    line, polygon = [feature["geometry"] for feature in result.geojson["features"]]
    assert line["type"] == "LineString"
    assert len(line["coordinates"]) == 3
    assert all(len(point) == 2 for point in line["coordinates"])
    assert polygon["type"] == "Polygon"
    assert polygon["coordinates"] == [[*line["coordinates"], line["coordinates"][0]]]


def test_insert_keeps_block_and_attributes(tmp_path, make_dxf):
    def build(msp, doc):
        doc.blocks.new("ASP-01")
        point = (500000, 2000000)
        insert = msp.add_blockref("ASP-01", point, dxfattribs={"rotation": 30})
        insert.add_attrib("MODELO", "5004", point)
        insert.add_attrib("RADIO", "10.5", point)

    path = make_dxf(tmp_path / "insert.dxf", build)
    feature = dxf_to_geojson(path, 32614).geojson["features"][0]
    assert feature["geometry"]["type"] == "Point"
    properties = feature["properties"]
    assert properties["bloque"] == "ASP-01"
    assert properties["atributos"] == {"MODELO": "5004", "RADIO": "10.5"}
    assert properties["rotacion"] == 30


def test_bylayer_color_resolved(tmp_path, make_dxf):
    def build(msp, doc):
        doc.layers.new("Principal", dxfattribs={"color": 1})
        _line(msp, "Principal")

    path = make_dxf(tmp_path / "color.dxf", build)
    result = dxf_to_geojson(path, 32614)
    assert result.geojson["features"][0]["properties"]["color"] == "#ff0000"


def test_accented_layer_names_preserved(tmp_path, make_dxf):
    def build(msp, doc):
        doc.layers.new("Válvulas")
        _line(msp, "Válvulas")

    path = make_dxf(tmp_path / "accent.dxf", build)
    result = dxf_to_geojson(path, 32614)
    assert result.geojson["features"][0]["properties"]["capa"] == "Válvulas"
    assert [layer["nombre"] for layer in result.summary["capas"]] == ["Válvulas"]
    assert '"Válvulas"' in json.dumps(result.geojson, ensure_ascii=False)


def test_unsupported_entities_counted(tmp_path, make_dxf):
    def build(msp, doc):
        msp.add_spline([(500000, 2000000), (500050, 2000040), (500100, 2000000)])
        _line(msp)

    path = make_dxf(tmp_path / "skipped.dxf", build)
    result = dxf_to_geojson(path, 32614)
    assert result.summary["skipped"] == {"SPLINE": 1}
    assert len(result.geojson["features"]) == 1


def test_empty_dxf_raises(tmp_path, make_dxf):
    path = make_dxf(tmp_path / "empty.dxf", lambda msp, doc: None)
    with pytest.raises(EmptyDesign):
        dxf_to_geojson(path, 32614)


def test_feet_units_warning(tmp_path, make_dxf):
    path = make_dxf(tmp_path / "feet.dxf", lambda msp, doc: _line(msp), insunits=2)
    assert "unidades" in dxf_to_geojson(path, 32614).warnings


def test_non_finite_coordinates_skipped(tmp_path, make_dxf):
    def build(msp, doc):
        msp.add_line((500000, 2000000), (1e12, 2000100))
        _line(msp)

    path = make_dxf(tmp_path / "invalid-coordinates.dxf", build)
    result = dxf_to_geojson(path, 32614)
    assert len(result.geojson["features"]) == 1
    assert result.summary["skipped"]["coordenadas_invalidas"] == 1
    assert "coordenadas_invalidas" in result.warnings
    json.dumps(result.geojson, allow_nan=False)


def test_entity_conversion_error_counted(tmp_path, make_dxf, monkeypatch):
    def build(msp, doc):
        msp.add_line((500100, 2000000), (500100, 2000100))
        _line(msp)

    original = dxf_import._entity_geometry

    def convert(entity):
        if entity.dxftype() == "LINE" and entity.dxf.start.x == 500100:
            raise ValueError("corrupt LINE")
        return original(entity)

    monkeypatch.setattr(dxf_import, "_entity_geometry", convert)
    path = make_dxf(tmp_path / "corrupt-entity.dxf", build)
    result = dxf_to_geojson(path, 32614)
    assert result.summary["skipped"]["error_LINE"] == 1
    assert len(result.geojson["features"]) == 1


def test_circle_and_arc_flattened(tmp_path, make_dxf):
    def build(msp, doc):
        msp.add_circle((500000, 2000000), radius=100)
        msp.add_arc((500000, 2000000), radius=100, start_angle=0, end_angle=90)

    path = make_dxf(tmp_path / "curves.dxf", build)
    circle, arc = dxf_to_geojson(path, 32614).geojson["features"]
    assert circle["geometry"]["type"] == "Polygon"
    ring = circle["geometry"]["coordinates"][0]
    assert len(ring) > 8
    assert ring[0] == ring[-1]
    assert arc["geometry"]["type"] == "LineString"


def test_hatch_outer_boundary(tmp_path, make_dxf):
    def build(msp, doc):
        hatch = msp.add_hatch()
        hatch.paths.add_polyline_path(
            [(500000, 2000000), (500100, 2000000), (500100, 2000100), (500000, 2000100)],
            is_closed=True,
        )

    path = make_dxf(tmp_path / "hatch.dxf", build)
    feature = dxf_to_geojson(path, 32614).geojson["features"][0]
    assert feature["geometry"]["type"] == "Polygon"
    assert feature["properties"]["kind"] == "area"
    ring = feature["geometry"]["coordinates"][0]
    assert len(ring) == 5
    assert ring[0] == ring[-1]


def test_mtext_plain_text(tmp_path, make_dxf):
    def build(msp, doc):
        msp.add_mtext(
            r"{\PLínea 1}",
            dxfattribs={"insert": (500000, 2000000)},
        )

    path = make_dxf(tmp_path / "mtext.dxf", build)
    feature = dxf_to_geojson(path, 32614).geojson["features"][0]
    assert feature["properties"]["texto"] == "\nLínea 1"


def test_true_color_used(tmp_path, make_dxf):
    def build(msp, doc):
        msp.add_line(
            (500000, 2000000),
            (500000, 2000100),
            dxfattribs={"true_color": 0x112233},
        )

    path = make_dxf(tmp_path / "true-color.dxf", build)
    feature = dxf_to_geojson(path, 32614).geojson["features"][0]
    assert feature["properties"]["color"] == "#112233"


def _coverage_props(tmp_path, make_dxf, shape, rotation=0.0, xscale=1.0, layer="L-SPRI-GOLF-COVG"):
    def build(msp, doc):
        block = doc.blocks.new("ASP-180-76.12-0-1")
        shape(block, layer)
        msp.add_blockref(
            "ASP-180-76.12-0-1",
            (500000, 2000000),
            dxfattribs={"rotation": rotation, "xscale": xscale, "yscale": xscale},
        )

    path = make_dxf(tmp_path / "cov.dxf", build)
    return dxf_to_geojson(path, 32614).geojson["features"][0]["properties"]


def test_insert_coverage_arc(tmp_path, make_dxf):
    props = _coverage_props(
        tmp_path, make_dxf, lambda b, layer: b.add_arc((0, 0), 23.2, 0, 180, dxfattribs={"layer": layer})
    )
    assert props["cobertura_radio_m"] == pytest.approx(23.2)
    assert props["cobertura_inicio"] == pytest.approx(0)
    assert props["cobertura_fin"] == pytest.approx(180)
    assert props["arco_grados"] == 180
    assert props["alcance_m"] == pytest.approx(23.2, abs=0.01)


def test_insert_coverage_arc_adds_rotation_and_wraps(tmp_path, make_dxf):
    props = _coverage_props(
        tmp_path, make_dxf, lambda b, layer: b.add_arc((0, 0), 10, 45, 135, dxfattribs={"layer": layer}),
        rotation=300,
    )
    assert props["cobertura_inicio"] == pytest.approx(345)
    assert props["cobertura_fin"] == pytest.approx(435)


def test_insert_coverage_scaled(tmp_path, make_dxf):
    props = _coverage_props(
        tmp_path, make_dxf, lambda b, layer: b.add_arc((0, 0), 10, 0, 90, dxfattribs={"layer": layer}),
        xscale=2.0,
    )
    assert props["cobertura_radio_m"] == pytest.approx(20)


def test_insert_coverage_full_circle(tmp_path, make_dxf):
    props = _coverage_props(
        tmp_path, make_dxf, lambda b, layer: b.add_circle((0, 0), 7, dxfattribs={"layer": layer}), rotation=40
    )
    assert props["cobertura_radio_m"] == pytest.approx(7)
    assert (props["cobertura_inicio"], props["cobertura_fin"]) == (0, 360)


def test_insert_coverage_full_arc(tmp_path, make_dxf):
    props = _coverage_props(
        tmp_path, make_dxf, lambda b, layer: b.add_arc((0, 0), 7, 0, 360, dxfattribs={"layer": layer})
    )
    assert (props["cobertura_inicio"], props["cobertura_fin"]) == (0, 360)


def test_insert_without_coverage_layer_has_no_coverage(tmp_path, make_dxf):
    props = _coverage_props(
        tmp_path, make_dxf, lambda b, layer: b.add_arc((0, 0), 5, 0, 90, dxfattribs={"layer": "OTRA"})
    )
    assert "cobertura_radio_m" not in props
    assert props["arco_grados"] == 180
