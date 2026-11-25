import type { Feature, FeatureCollection } from "geojson";

export function groupByLayer(collection: FeatureCollection): Map<string, Feature[]> {
  const layers = new Map<string, Feature[]>();
  for (const feature of collection.features) {
    const capa = feature.properties?.capa;
    const name = typeof capa === "string" ? capa : "Sin capa";
    const layer = layers.get(name);
    if (layer) {
      layer.push(feature);
    } else {
      layers.set(name, [feature]);
    }
  }
  return layers;
}

export function styleFor(feature: Feature): {
  color: string;
  width: number;
  fill: string | null;
  marker: "punto" | "texto" | null;
} {
  const candidate = feature.properties?.color;
  const color = typeof candidate === "string" && /^#[\da-f]{6}$/i.test(candidate)
    ? candidate
    : "#ffffff";
  const kind = feature.properties?.kind;
  const marker = kind === "bloque" ? "punto" : kind === "texto" ? "texto" : null;
  let fill = null;
  if (feature.geometry?.type === "Polygon" || feature.geometry?.type === "MultiPolygon") {
    const rgb = [1, 3, 5].map((start) => Number.parseInt(color.slice(start, start + 2), 16));
    fill = `rgba(${rgb.join(",")},0.25)`;
  }
  return { color, width: 3, fill, marker };
}
