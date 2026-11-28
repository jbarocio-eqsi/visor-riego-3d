export type SprinklerType = "rotor" | "aspersor" | "boquilla_rotativa" | "inundador" | "goteo";
export type SprinklerScope = "bloque" | "individual";
export interface SprinklerSetting { scope: SprinklerScope; key: string; tipo: SprinklerType }

export const sprinklerLabels: Record<SprinklerType, string> = {
  rotor: "Rotor", aspersor: "Aspersor", boquilla_rotativa: "Boquilla rotativa",
  inundador: "Inundador", goteo: "Goteo",
};

export function resolveSprinkler(settings: SprinklerSetting[], block: string, handle: string): SprinklerType | undefined {
  return settings.find(s => s.scope === "individual" && s.key === handle)?.tipo
    ?? settings.find(s => s.scope === "bloque" && s.key === block)?.tipo;
}

export function sprinklerParameters(tipo: SprinklerType, arc: unknown, range: unknown) {
  const validRange = typeof range === "number" && Number.isFinite(range) && range > 0;
  const radius = validRange ? range : 5;
  const degrees = validRange && typeof arc === "number" && Number.isFinite(arc) && arc > 0 ? Math.min(360, arc) : 360;
  return { radius: tipo === "inundador" ? Math.min(radius, 2) : radius, arc: degrees,
    streams: tipo === "boquilla_rotativa" ? 4 : tipo === "inundador" ? 7 : 1 };
}

// Angles are measured in degrees around the block rotation.
export function sectorAngle(rotation: number, arc: number, fraction: number): number {
  return rotation - arc / 2 + arc * Math.max(0, Math.min(1, fraction));
}

import type { FeatureCollection, GeoJsonProperties } from "geojson";
export const DRIP_LAYER_PATTERN = /^L-DRIP$/i;
export function isSprinklerPoint(p: GeoJsonProperties | undefined, geometry: string): boolean { return geometry === "Point" && p?.kind === "bloque" && typeof p.capa === "string" && /^L-SPRI-GOLF-SYMB$/i.test(p.capa); }
export function resolveSector(p: GeoJsonProperties | undefined) {
  const num = (x: unknown): x is number => typeof x === "number" && Number.isFinite(x);
  const radius = num(p?.cobertura_radio_m) && p.cobertura_radio_m > 0 ? p.cobertura_radio_m : num(p?.alcance_m) && p.alcance_m > 0 ? p.alcance_m : 5;
  if (num(p?.cobertura_inicio) && num(p?.cobertura_fin)) { const start = p.cobertura_inicio; let end = p.cobertura_fin; while (end <= start) end += 360; return { start, end: Math.min(end, start + 360), radius }; }
  const arc = num(p?.arco_grados) && p.arco_grados > 0 ? Math.min(360, p.arco_grados) : 360;
  const center = num(p?.rotacion) ? p.rotacion + 90 : 180;
  return { start: center - arc / 2, end: center + arc / 2, radius };
}
export function curtainHeight(radius: number, distance: number): number {
  if (radius <= 0) return 0;
  const d = Math.max(0, Math.min(radius, distance));
  return 0.3 + d - (radius + 0.3) * d * d / (radius * radius);
}

// Two vertices per radial sample: ground and the upper trajectory.
export function buildRotorMesh(radius: number, radial: number) {
  const positions: number[] = [], indices: number[] = [];
  for (let j = 0; j <= radial; j++) {
    const d = radius * j / radial;
    positions.push(d, 0, 0, d, 0, curtainHeight(radius, d));
  }
  for (let j = 0; j < radial; j++) {
    const a = j * 2;
    indices.push(a, a + 2, a + 1, a + 2, a + 3, a + 1);
  }
  return { positions, indices };
}
export function buildCurtainMesh(radius: number, start: number, end: number, angular: number, radial: number) {
  const positions: number[] = [], st: number[] = [], indices: number[] = [];
  for (let i = 0; i <= angular; i++) for (let j = 0; j <= radial; j++) { const a = (start + (end - start) * i / angular) * Math.PI / 180, d = radius * j / radial; positions.push(Math.cos(a) * d, Math.sin(a) * d, curtainHeight(radius, d)); st.push(i / angular, j / radial); }
  for (let i = 0; i < angular; i++) for (let j = 0; j < radial; j++) { const a = i * (radial + 1) + j, b = a + radial + 1; indices.push(a, b, a + 1, b, b + 1, a + 1); }
  return { positions, st, indices };
}
type Sector = { start: number; end: number; radius: number };
export const sweepWidth = (s: Sector, width: number) => Math.min(width, s.end - s.start);
export function sweepCenter(s: Sector, width: number, phase: number) { const span = s.end - s.start, p = ((phase % 1) + 1) % 1; if (span >= 360) return s.start + span * p; const half = sweepWidth(s, width) / 2, t = p <= 0.5 ? p * 2 : 2 - p * 2; return s.start + half + (span - 2 * half) * t; }
export const jetPlan = (radius: number) => Array.from({length: 12}, (_, i) => ({ radius: radius * [1, 0.75, 0.45][Math.floor(i / 4)], phase: i / 12 }));
export function findDripLines(collection: FeatureCollection) { return collection.features.flatMap(f => { if (typeof f.properties?.capa !== "string" || !DRIP_LAYER_PATTERN.test(f.properties.capa)) return []; if (f.geometry?.type === "LineString") return [f.geometry.coordinates]; if (f.geometry?.type === "MultiLineString") return f.geometry.coordinates; return []; }); }
export const hasDripLines = (c: FeatureCollection | undefined) => !!c && findDripLines(c).length > 0;
export function parseDripSpacing(value: string) { const n = Number(value.replace(",", ".")); return value.trim() && Number.isFinite(n) ? Math.max(0.05, n) : 0.3; }
export const dripBandWidth = (spacing: number) => Math.max(spacing * 2, 0.5);
export const dripOpacity = (spacing: number) => Math.min(0.5, Math.max(0.12, 0.25 / Math.sqrt(spacing)));
