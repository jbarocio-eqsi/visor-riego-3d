import json

import pytest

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
