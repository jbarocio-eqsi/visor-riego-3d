import type { Feature, FeatureCollection } from "geojson";
import { describe, expect, it } from "vitest";
import { groupByLayer, styleFor } from "./layers";

describe("capas del diseño", () => {
  it("agrupa tres elementos en dos capas", () => {
    const features: Feature[] = ["Válvulas", "Tuberías", "Válvulas"].map((capa) => ({
      type: "Feature",
      geometry: { type: "Point", coordinates: [0, 0] },
      properties: { capa },
    }));
    const collection: FeatureCollection = { type: "FeatureCollection", features };

    expect(groupByLayer(collection)).toEqual(new Map([
      ["Válvulas", [features[0], features[2]]],
      ["Tuberías", [features[1]]],
    ]));
  });

  it("aplica un relleno con alfa 0.25 al polígono", () => {
    const polygon: Feature = {
      type: "Feature",
      geometry: { type: "Polygon", coordinates: [[[0, 0], [1, 0], [1, 1], [0, 0]]] },
      properties: { color: "#ff0000" },
    };

    expect(styleFor(polygon).fill).toBe("rgba(255,0,0,0.25)");
  });

  it("marca los puntos de texto como etiquetas", () => {
    const point: Feature = {
      type: "Feature",
      geometry: { type: "Point", coordinates: [0, 0] },
      properties: { kind: "texto" },
    };

    expect(styleFor(point).marker).toBe("texto");
  });
});
