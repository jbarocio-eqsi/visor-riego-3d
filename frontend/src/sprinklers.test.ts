import { describe, expect, it } from "vitest";
import type { FeatureCollection } from "geojson";
import {
  buildCurtainMesh, buildRotorMesh, curtainHeight, DRIP_LAYER_PATTERN, dripBandWidth, dripOpacity, findDripLines, hasDripLines,
  isSprinklerPoint, jetPlan, parseDripSpacing, resolveSector, resolveSprinkler, sweepCenter, sweepWidth,
} from "./sprinklers";

describe("aspersores", () => {
  it("prioriza la configuración individual y permite heredar el bloque", () => {
    const settings = [{ scope: "bloque" as const, key: "A", tipo: "rotor" as const },
      { scope: "individual" as const, key: "1", tipo: "goteo" as const }];
    expect(resolveSprinkler(settings, "A", "1")).toBe("goteo");
    expect(resolveSprinkler(settings, "A", "2")).toBe("rotor");
    expect(resolveSprinkler(settings, "B", "2")).toBeUndefined();
  });

  it("solo la capa SYMB es aspersor", () => {
    expect(isSprinklerPoint({ kind: "bloque", capa: "L-SPRI-GOLF-SYMB" }, "Point")).toBe(true);
    expect(isSprinklerPoint({ kind: "bloque", capa: "L-SPRI-GOLF-CTRL" }, "Point")).toBe(false);
    expect(isSprinklerPoint({ kind: "texto", capa: "L-SPRI-GOLF-SYMB" }, "Point")).toBe(false);
    expect(isSprinklerPoint({ kind: "bloque", capa: "L-SPRI-GOLF-SYMB" }, "LineString")).toBe(false);
    expect(isSprinklerPoint(null, "Point")).toBe(false);
  });

  it("sector: usa la cobertura del bloque, respaldo y valores por defecto", () => {
    expect(resolveSector({ cobertura_radio_m: 23.2, cobertura_inicio: 0, cobertura_fin: 180 }))
      .toEqual({ start: 0, end: 180, radius: 23.2 });
    expect(resolveSector({ cobertura_radio_m: 10, cobertura_inicio: 345, cobertura_fin: 35 }))
      .toEqual({ start: 345, end: 395, radius: 10 });
    expect(resolveSector({ cobertura_radio_m: 10, cobertura_inicio: 0, cobertura_fin: 360 }))
      .toEqual({ start: 0, end: 360, radius: 10 });
    expect(resolveSector({ alcance_m: 8, arco_grados: 90, rotacion: 0 })).toEqual({ start: 45, end: 135, radius: 8 });
    expect(resolveSector({ alcance_m: 8, rotacion: 30 })).toEqual({ start: -60, end: 300, radius: 8 });
    expect(resolveSector({})).toEqual({ start: 0, end: 360, radius: 5 });
    expect(resolveSector(undefined)).toEqual({ start: 0, end: 360, radius: 5 });
  });

  it("perfil a 45 grados sin limite de altura", () => {
    for (const radius of [20, 100]) {
      expect(curtainHeight(radius, 0)).toBeCloseTo(0.3);
      expect(curtainHeight(radius, radius)).toBeCloseTo(0);
      expect(curtainHeight(radius, 1) - curtainHeight(radius, 0)).toBeCloseTo(1 - (radius + 0.3) / (radius * radius));
      expect(curtainHeight(radius, radius * radius / (2 * (radius + 0.3)))).toBeCloseTo(0.3 + radius * radius / (4 * (radius + 0.3)));
    }
    expect(curtainHeight(100, 50)).toBeGreaterThan(6);
    expect(curtainHeight(0, 1)).toBe(0);
  });
  it("rotor rellena desde el suelo hasta la trayectoria", () => {
    const mesh = buildRotorMesh(20, 24);
    expect(mesh.indices).toHaveLength(24 * 6);
    expect(Math.max(...mesh.indices)).toBe(49);
    for (let j = 0; j <= 24; j++) {
      const offset = j * 6, d = 20 * j / 24;
      expect(mesh.positions[offset]).toBeCloseTo(d);
      expect(mesh.positions[offset + 2]).toBe(0);
      expect(mesh.positions[offset + 5]).toBeCloseTo(curtainHeight(20, d));
      if (j < 24) expect(mesh.indices.slice(j * 6, j * 6 + 6)).toEqual([j * 2, j * 2 + 2, j * 2 + 1, j * 2 + 2, j * 2 + 3, j * 2 + 1]);
    }
  });
  it("malla: vértices, índices válidos y curvada vista de lado", () => {
    const mesh = buildCurtainMesh(10, 0, 90, 6, 8);
    expect(mesh.positions.length / 3).toBe(7 * 9);
    expect(mesh.st.length / 2).toBe(7 * 9);
    expect(mesh.indices.length).toBe(6 * 8 * 6);
    expect(Math.max(...mesh.indices)).toBe(7 * 9 - 1);
    const zs = mesh.positions.filter((_, i) => i % 3 === 2);
    expect(Math.max(...zs)).toBeGreaterThan(2);
  });

  it("malla sectorial respeta los ángulos de inicio y fin", () => {
    const mesh = buildCurtainMesh(10, 30, 120, 6, 8);
    const point = (angular: number) => mesh.positions.slice((angular * 9 + 8) * 3, (angular * 9 + 8) * 3 + 3);
    for (const [index, angle] of [[0, 30], [6, 120]]) {
      const [x, y, z] = point(index);
      expect(Math.atan2(y, x) * 180 / Math.PI).toBeCloseTo(angle);
      expect(z).toBeCloseTo(0);
    }
    expect(mesh.positions[2]).toBeCloseTo(0.3);
  });
  it("rotor: el borde nunca sale del arco", () => {
    const sector = { start: 0, end: 180, radius: 10 };
    const half = sweepWidth(sector, 8) / 2;
    for (let i = 0; i <= 400; i++) {
      const center = sweepCenter(sector, 8, i / 100);
      expect(center - half).toBeGreaterThanOrEqual(sector.start - 1e-9);
      expect(center + half).toBeLessThanOrEqual(sector.end + 1e-9);
    }
    expect(sweepCenter(sector, 8, 0)).toBeCloseTo(4);
    expect(sweepCenter(sector, 8, 0.5)).toBeCloseTo(176);
    const narrow = { start: 10, end: 14, radius: 5 };
    expect(sweepWidth(narrow, 8)).toBe(4);
    expect(sweepCenter(narrow, 8, 0.3)).toBeCloseTo(12);
  });

  it("rotor de 360 gira continuo", () => {
    const sector = { start: 0, end: 360, radius: 5 };
    expect(sweepCenter(sector, 8, 0.25)).toBeCloseTo(90);
    expect(sweepCenter(sector, 8, 0.99)).toBeGreaterThan(350);
  });

  it("boquilla rotativa: 12 chorros, 4 por radio al 100/75/45 %", () => {
    const jets = jetPlan(20);
    expect(jets.length).toBeGreaterThanOrEqual(10);
    expect(jets.length).toBe(12);
    for (const fraction of [1, 0.75, 0.45]) {
      expect(jets.filter(j => Math.abs(j.radius - 20 * fraction) < 1e-9)).toHaveLength(4);
    }
    expect(new Set(jets.map(j => j.phase)).size).toBe(12);
  });

  it("detecta líneas de goteo por el nombre de la capa", () => {
    expect(DRIP_LAYER_PATTERN.test("L-IRRI-DRIP")).toBe(false);
    expect(DRIP_LAYER_PATTERN.test("L-DRIP")).toBe(true);
    expect(DRIP_LAYER_PATTERN.test("L-SPRI-GOLF-SYMB")).toBe(false);
    const line = { type: "LineString" as const, coordinates: [[0, 0], [0, 1]] };
    const collection: FeatureCollection = { type: "FeatureCollection", features: [
      { type: "Feature", geometry: line, properties: { capa: "L-SPRI-PIPE" } },
      { type: "Feature", geometry: { type: "Point", coordinates: [0, 0] }, properties: { capa: "L-DRIP" } },
    ] };
    expect(hasDripLines(collection)).toBe(false);
    collection.features.push(
      { type: "Feature", geometry: line, properties: { capa: "L-DRIP" } },
      { type: "Feature", geometry: { type: "MultiLineString", coordinates: [line.coordinates, line.coordinates] }, properties: { capa: "L-DRIP" } });
    expect(findDripLines(collection)).toHaveLength(3);
    expect(hasDripLines(undefined)).toBe(false);
  });

  it("goteo: espaciado, ancho y opacidad", () => {
    expect(parseDripSpacing("0,5")).toBe(0.5);
    expect(parseDripSpacing("0.01")).toBe(0.05);
    expect(parseDripSpacing("")).toBe(0.3);
    expect(parseDripSpacing("abc")).toBe(0.3);
    expect(dripBandWidth(0.1)).toBe(0.5);
    expect(dripBandWidth(1)).toBe(2);
    expect(dripOpacity(0.05)).toBeLessThanOrEqual(0.5);
    expect(dripOpacity(0.1)).toBeGreaterThan(dripOpacity(1));
  });
});
