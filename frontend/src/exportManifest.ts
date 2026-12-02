import type { SprinklerSetting } from "./sprinklers";

export interface ExportManifest {
  version: 1;
  name: string;
  bounds_wgs84: [number, number, number, number];
  ortho: { minZoom: number; maxZoom: number } | null;
  terrain: { minZoom: number; maxZoom: number } | null;
  sprinklerSettings: SprinklerSetting[];
  dripSpacing: number;
  exportedAt: string;
}

export function parseExportManifest(value: unknown): ExportManifest {
  const fail = (): never => { throw new Error("El manifiesto de exportación no es válido."); };
  if (!value || typeof value !== "object" || Array.isArray(value)) return fail();
  const obj = value as Record<string, unknown>;
  const bounds = obj.bounds_wgs84;
  if (obj.version !== 1 || typeof obj.name !== "string" || !obj.name.trim() || !Array.isArray(bounds) || bounds.length !== 4 || !bounds.every(n => typeof n === "number" && Number.isFinite(n)) || bounds[0] < -180 || bounds[2] > 180 || bounds[1] < -85.051129 || bounds[3] > 85.051129 || bounds[0] >= bounds[2] || bounds[1] >= bounds[3]) return fail();
  const zoom = (v: unknown): v is { minZoom: number; maxZoom: number } | null => {
    if (v === null) return true;
    if (!v || typeof v !== "object" || Array.isArray(v)) return false;
    const z = v as Record<string, unknown>;
    return Number.isInteger(z.minZoom) && Number.isInteger(z.maxZoom) && (z.minZoom as number) >= 0 && (z.maxZoom as number) <= 30 && (z.minZoom as number) <= (z.maxZoom as number);
  };
  if (!zoom(obj.ortho) || !zoom(obj.terrain) || !Array.isArray(obj.sprinklerSettings) || !obj.sprinklerSettings.every(s => s && typeof s === "object" && (s.scope === "bloque" || s.scope === "individual") && typeof s.key === "string" && s.key.length > 0 && ["rotor", "aspersor", "boquilla_rotativa", "inundador", "goteo"].includes(s.tipo)) || typeof obj.dripSpacing !== "number" || !Number.isFinite(obj.dripSpacing) || obj.dripSpacing <= 0 || typeof obj.exportedAt !== "string" || !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/.test(obj.exportedAt) || !Number.isFinite(Date.parse(obj.exportedAt))) return fail();
  const copyZoom = (z: { minZoom: number; maxZoom: number } | null) => z && ({ minZoom: z.minZoom, maxZoom: z.maxZoom });
  return { version: 1, name: obj.name, bounds_wgs84: [...bounds] as ExportManifest["bounds_wgs84"], ortho: copyZoom(obj.ortho), terrain: copyZoom(obj.terrain), sprinklerSettings: obj.sprinklerSettings.map((s: SprinklerSetting) => ({ scope: s.scope, key: s.key, tipo: s.tipo })), dripSpacing: obj.dripSpacing, exportedAt: obj.exportedAt };
}
