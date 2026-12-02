import { describe, expect, it } from "vitest";
import { parseExportManifest } from "./exportManifest";

const valid = { version: 1, name: "Prueba", bounds_wgs84: [-100, 20, -99, 21], ortho: { minZoom: 0, maxZoom: 20 }, terrain: null, sprinklerSettings: [{ scope: "bloque", key: "A", tipo: "rotor" }], dripSpacing: 0.3, exportedAt: "2026-12-02T12:00:00Z" };
describe("parseExportManifest", () => {
  it("acepta un manifiesto válido y descarta campos adicionales", () => {
    expect(parseExportManifest({ ...valid, localPath: "privado" })).toEqual(valid);
  });
  it("rechaza con mensaje en español", () => {
    expect(() => parseExportManifest({ ...valid, version: 2 })).toThrow(/manifiesto/);
    expect(() => parseExportManifest(null)).toThrow(/manifiesto/);
    expect(() => parseExportManifest([])).toThrow(/manifiesto/);
  });
  it.each([{ bounds_wgs84: [0, 0, 1] }, { bounds_wgs84: [0, 0, 1, "2"] }, { bounds_wgs84: [0, 0, 1, NaN] }, { bounds_wgs84: [10, 0, 5, 1] }, { bounds_wgs84: "x" }, { name: "" }, { sprinklerSettings: [{ scope: "bloque", key: "", tipo: "rotor" }] }, { sprinklerSettings: [{ scope: "bloque", key: "A", tipo: "otro" }] }, { sprinklerSettings: [null] }, { sprinklerSettings: "no" }])("rechaza bounds o ajustes mal formados: %o", (change) => {
    expect(() => parseExportManifest({ ...valid, ...change })).toThrow(/manifiesto/);
  });
  it.each([{ version: 2 }, { bounds_wgs84: [0, 0, 0, 1] }, { ortho: { minZoom: 5, maxZoom: 4 } }, { terrain: undefined }, { sprinklerSettings: [{ scope: "otro", key: "A", tipo: "rotor" }] }, { dripSpacing: 0 }, { exportedAt: "ayer" }])("rechaza datos inválidos: %o", (change) => {
    expect(() => parseExportManifest({ ...valid, ...change })).toThrow();
  });
});
