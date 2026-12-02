import "cesium/Build/Cesium/Widgets/widgets.css";
import type { FeatureCollection } from "geojson";
import { groupByLayer } from "./layers";
import { parseExportManifest } from "./exportManifest";
import { createViewer, setLayerVisible, setViewMode, showDesign, showOrtho, updateSprinklers } from "./viewer";

const app = document.querySelector<HTMLElement>("#app")!;
document.body.style.margin = "0";
app.style.cssText = "display:flex;height:100vh;font-family:sans-serif";
const panel = document.createElement("aside");
panel.style.cssText = "width:240px;overflow:auto;padding:1rem;box-sizing:border-box;background:#f5f5f5";
const map = document.createElement("div");
map.style.cssText = "position:relative;flex:1;min-width:0";
app.append(panel, map);

async function start(): Promise<void> {
  const [manifestResponse, designResponse] = await Promise.all([fetch("./data/manifest.json"), fetch("./data/design.geojson")]);
  if (!manifestResponse.ok || !designResponse.ok) throw new Error("No se pudieron cargar los datos del proyecto.");
  const manifest = parseExportManifest(await manifestResponse.json());
  const design: FeatureCollection = await designResponse.json();
  if (design.type !== "FeatureCollection" || !Array.isArray(design.features)) throw new Error("El diseño no es válido.");
  const title = document.createElement("h1"); title.textContent = manifest.name; panel.append(title);
  const viewer = createViewer(map);
  setViewMode(viewer, "3D", manifest.terrain ? { url: (z, x, y) => `./data/terrain/${z}/${x}/${y}.png`, maximumLevel: manifest.terrain.maxZoom } : null, true, manifest.bounds_wgs84);
  if (manifest.ortho) showOrtho(viewer, { url: "./data/ortho/{z}/{x}/{y}.png", minimumLevel: manifest.ortho.minZoom, maximumLevel: manifest.ortho.maxZoom }, manifest.bounds_wgs84);
  showDesign(viewer, design);
  const heading = document.createElement("h2"); heading.textContent = "Capas"; panel.append(heading);
  const checkbox = (label: string, change: (checked: boolean) => void, checked = true) => {
    const row = document.createElement("label"); row.style.display = "block";
    const input = document.createElement("input"); input.type = "checkbox"; input.checked = checked;
    input.addEventListener("change", () => change(input.checked)); row.append(input, ` ${label}`); panel.append(row);
  };
  for (const name of groupByLayer(design).keys()) checkbox(name, checked => setLayerVisible(name, checked));
  checkbox("Simular riego en 3D", checked => updateSprinklers(viewer, manifest.sprinklerSettings, checked, manifest.dripSpacing), false);
}
void start().catch((error: unknown) => { panel.textContent = error instanceof Error ? error.message : "No se pudo abrir el proyecto."; });
