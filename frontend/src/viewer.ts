import {
  ArcType,
  BoundingSphere,
  CallbackProperty,
  Entity,
  Cartesian2,
  Cartesian3,
  Matrix4,
  Transforms,
  PolygonHierarchy,
  Cartographic,
  Color,
  ColorMaterialProperty,
  ConstantProperty,
  EllipsoidTerrainProvider,
  GeoJsonDataSource,
  HeadingPitchRange,
  HeightReference,
  ImageryLayer,
  Ion,
  LabelGraphics,
  LabelStyle,
  Math as CesiumMath,
  PointGraphics,
  PolylineGraphics,
  Rectangle,
  Resource,
  SceneMode,
  sampleTerrain,
  sampleTerrainMostDetailed,
  UrlTemplateImageryProvider,
  VerticalOrigin,
  Viewer,
} from "cesium";
import type { FeatureCollection, GeoJsonProperties } from "geojson";
import type { Bounds } from "./api";
import { groupByLayer, styleFor } from "./layers";
import { densify, distanceMeters, smoothProfile, type LonLat } from "./profile";
import { createTerrainProvider } from "./terrain";
import { resolveSprinkler, resolveSector, isSprinklerPoint, curtainHeight, buildRotorMesh, sweepCenter, sweepWidth, jetPlan, findDripLines, dripBandWidth, dripOpacity, type SprinklerSetting } from "./sprinklers";

const LINE_OFFSET_METERS = 0.3;
// El proveedor local no publica un nivel máximo. En z19 su malla de 65 nodos
// tiene una separación de unos 1.2 m en el ecuador, suficiente para el paso de 2 m.
const LINE_TERRAIN_LEVEL = 19;

let layers = new Map<string, GeoJsonDataSource>();
const orthoLayers = new WeakMap<Viewer, ImageryLayer>();
const viewerErrors = new WeakMap<Viewer, HTMLElement>();
const viewIs3D = new WeakMap<Viewer, boolean>();
const lastDesign = new WeakMap<Viewer, FeatureCollection>();
const sprinklerStates = new WeakMap<Viewer, { settings: SprinklerSetting[]; enabled: boolean; entities: Entity[]; spacing: number }>();
const frameRequests = new WeakMap<Viewer, number>();

export function createViewer(el: HTMLElement): Viewer {
  Ion.defaultAccessToken = "";
  layers = new Map();
  const viewer = new Viewer(el, {
    baseLayer: false,
    sceneMode: SceneMode.SCENE2D,
    sceneModePicker: false,
    geocoder: false,
    baseLayerPicker: false,
    timeline: false,
    animation: false,
    homeButton: false,
    navigationHelpButton: false,
    fullscreenButton: false,
    infoBox: false,
  });
  const ficha = document.createElement("aside");
  ficha.className = "ficha";
  ficha.setAttribute("aria-label", "Ficha del elemento");
  ficha.hidden = true;
  const error = document.createElement("p");
  error.className = "map-error";
  error.setAttribute("role", "alert");
  error.hidden = true;
  el.append(ficha, error);
  viewerErrors.set(viewer, error);
  viewer.selectedEntityChanged.addEventListener(() => {
    showFicha(ficha, viewer.selectedEntity?.properties?.getValue(viewer.clock.currentTime));
  });
  return viewer;
}

function showFicha(ficha: HTMLElement, properties: GeoJsonProperties | undefined): void {
  ficha.replaceChildren();
  ficha.hidden = !properties;
  if (!properties) return;

  for (const [label, value] of [["Capa", properties.capa], ["Bloque", properties.bloque], ["Texto", properties.texto]]) {
    if (value == null) continue;
    const row = document.createElement("p");
    const title = document.createElement("strong");
    title.textContent = label;
    row.append(title, ` ${value}`);
    ficha.append(row);
  }

  if (properties.atributos && typeof properties.atributos === "object") {
    const table = document.createElement("table");
    table.createCaption().textContent = "Atributos";
    const body = table.createTBody();
    for (const [name, value] of Object.entries(properties.atributos)) {
      const row = body.insertRow();
      const label = document.createElement("th");
      label.scope = "row";
      label.textContent = name;
      row.append(label);
      row.insertCell().textContent = String(value);
    }
    ficha.append(table);
  }
}

export function showOrtho(viewer: Viewer, projectId: number, bounds: Bounds): void {
  const rectangle = Rectangle.fromDegrees(...bounds);
  const oldLayer = orthoLayers.get(viewer);
  if (oldLayer) viewer.imageryLayers.remove(oldLayer);
  const provider = new UrlTemplateImageryProvider({
    url: new Resource({
      url: `/api/projects/${projectId}/ortho/tiles/{z}/{x}/{y}.png`,
      queryParameters: { v: Date.now() },
    }),
    rectangle,
  });
  orthoLayers.set(viewer, viewer.imageryLayers.addImageryProvider(provider));
  if (viewIs3D.get(viewer)) frame3D(viewer, rectangle);
  else viewer.camera.flyTo({ destination: rectangle });
}

/**
 * Encuadra el rectángulo con la cámara inclinada 45° orbitando su centro, a distancia proporcional a su tamaño.
 * La altura del centro se toma del terreno (asíncrono); si no se puede muestrear, se usa 0.
 * Si mientras tanto el visor sale de 3D, se destruye o llega otra petición, no mueve la cámara.
 */
function frame3D(viewer: Viewer, rectangle: Rectangle): void {
  const center = Rectangle.center(rectangle);
  const radius = BoundingSphere.fromRectangle3D(rectangle).radius;
  const request = (frameRequests.get(viewer) ?? 0) + 1;
  frameRequests.set(viewer, request);

  const fly = (height: number): void => {
    if (viewer.isDestroyed() || !viewIs3D.get(viewer) || frameRequests.get(viewer) !== request) return;
    const sphere = new BoundingSphere(Cartesian3.fromRadians(center.longitude, center.latitude, height), radius);
    viewer.camera.flyToBoundingSphere(sphere, {
      duration: 0,
      offset: new HeadingPitchRange(0, CesiumMath.toRadians(-45), radius * 2.5),
    });
  };

  sampleTerrain(viewer.terrainProvider, 14, [center]).then(
    (sampled) => {
      const height = sampled[0]?.height;
      fly(typeof height === "number" && Number.isFinite(height) ? height : 0);
    },
    () => fly(0),
  );
}

async function fitDesignLine(viewer: Viewer, line: PolylineGraphics, current: Map<string, GeoJsonDataSource>): Promise<void> {
  const positions: Cartesian3[] = line.positions?.getValue(viewer.clock.currentTime) ?? [];
  if (positions.length < 2) return;
  const coords = densify(positions.map((position): LonLat => {
    const point = Cartographic.fromCartesian(position);
    return [CesiumMath.toDegrees(point.longitude), CesiumMath.toDegrees(point.latitude)];
  }));
  const points = coords.map(([lon, lat]) => Cartographic.fromDegrees(lon, lat));
  const provider = viewer.terrainProvider;
  const sampled = provider.availability
    ? await sampleTerrainMostDetailed(provider, points)
    : await sampleTerrain(provider, LINE_TERRAIN_LEVEL, points);
  if (viewer.isDestroyed() || !viewIs3D.get(viewer) || layers !== current || viewer.terrainProvider !== provider) return;
  const heights = sampled.map(point => point.height);
  if (heights.length !== coords.length || !heights.every(Number.isFinite)) return;
  const distances = [0];
  for (let i = 1; i < coords.length; i++) {
    distances.push(distances[i - 1] + distanceMeters(coords[i - 1], coords[i]));
  }
  const smooth = smoothProfile(distances, heights);
  line.positions = new ConstantProperty(sampled.map((point, i) =>
    Cartesian3.fromRadians(point.longitude, point.latitude, smooth[i] + LINE_OFFSET_METERS)));
  line.arcType = new ConstantProperty(ArcType.NONE);
  line.clampToGround = new ConstantProperty(false);
}

export function showDesign(viewer: Viewer, collection: FeatureCollection): void {
  lastDesign.set(viewer, collection);
  const visibility = new Map<string, boolean>();
  for (const [name, source] of layers) {
    visibility.set(name, source.show);
    viewer.dataSources.remove(source, true);
  }
  viewer.selectedEntity = undefined;
  const current = new Map<string, GeoJsonDataSource>();
  layers = current;
  const error = viewerErrors.get(viewer);
  if (error) error.hidden = true;

  const is3D = viewIs3D.get(viewer) ?? false;

  for (const [name, features] of groupByLayer(collection)) {
    const source = new GeoJsonDataSource(name);
    source.show = visibility.get(name) ?? true;
    current.set(name, source);
    const layerCollection: FeatureCollection = {
      type: "FeatureCollection",
      features: features.map((feature, index) => ({
        ...feature,
        properties: { ...feature.properties, featureIndex: index },
      })),
    };
    void source.load(layerCollection).then(() => {
      if (viewer.isDestroyed() || layers !== current) return;
      for (const entity of source.entities.values) {
        const time = viewer.clock.currentTime;
        const index = entity.properties?.getValue(time).featureIndex;
        const feature = features[index];
        if (!feature) continue;
        const style = styleFor(feature);
        const color = Color.fromCssColorString(style.color);

        if (entity.polyline) {
          entity.polyline.width = new ConstantProperty(style.width);
          entity.polyline.material = new ColorMaterialProperty(color);
          if (is3D) {
            entity.polyline.clampToGround = new ConstantProperty(true);
            if (feature.geometry?.type === "LineString" || feature.geometry?.type === "MultiLineString") {
              void fitDesignLine(viewer, entity.polyline, current).catch(() => {
                // Ante un fallo se conserva la línea pegada al terreno.
              });
            }
          }
        }
        if (entity.polygon && style.fill) {
          entity.polygon.material = new ColorMaterialProperty(Color.fromCssColorString(style.fill));
          entity.polygon.outline = new ConstantProperty(false);
          const positions: Cartesian3[] = entity.polygon.hierarchy?.getValue(time)?.positions ?? [];
          if (positions.length) {
            const polyline = new PolylineGraphics({
              positions: [...positions, positions[0]],
              width: style.width,
              material: color,
            });
            if (is3D) {
              polyline.clampToGround = new ConstantProperty(true);
            }
            entity.polyline = polyline;
          }
        }
        if (style.marker === "punto" && entity.position) {
          entity.billboard = undefined;
          entity.point = new PointGraphics({
            color,
            pixelSize: 8,
            ...(is3D ? { heightReference: HeightReference.CLAMP_TO_GROUND } : {}),
          });
        }
        if (style.marker === "texto" && entity.position) {
          entity.billboard = undefined;
          entity.label = new LabelGraphics({
            text: feature.properties?.texto ?? "",
            font: "14px sans-serif",
            fillColor: color,
            outlineColor: Color.BLACK,
            outlineWidth: 3,
            style: LabelStyle.FILL_AND_OUTLINE,
            verticalOrigin: VerticalOrigin.BOTTOM,
            pixelOffset: new Cartesian2(0, -3),
            ...(is3D ? { heightReference: HeightReference.CLAMP_TO_GROUND } : {}),
          });
        }
      }
      return viewer.dataSources.add(source);
    }).catch(() => {
      if (!viewer.isDestroyed() && layers === current && error) {
        error.textContent = `No se pudo dibujar la capa «${name}».`;
        error.hidden = false;
      }
    });
  }
}

export function clearSprinklers(viewer: Viewer): void {
  const state = sprinklerStates.get(viewer);
  if (!state || viewer.isDestroyed()) return;
  for (const entity of state.entities) viewer.entities.remove(entity);
  state.entities = [];
}

export function updateSprinklers(viewer: Viewer, settings: SprinklerSetting[], enabled: boolean, spacing = sprinklerStates.get(viewer)?.spacing ?? 0.3): void {
  clearSprinklers(viewer);
  const state = { settings, enabled, spacing, entities: [] as Entity[] };
  sprinklerStates.set(viewer, state);
  const design = lastDesign.get(viewer);
  if (!enabled || !viewIs3D.get(viewer) || !design) return;
  if (settings.some(s => s.tipo === "goteo")) {
    for (const coordinates of findDripLines(design)) {
      if (coordinates.length < 2) continue;
      state.entities.push(viewer.entities.add({ corridor: { positions: Cartesian3.fromDegreesArray(coordinates.flatMap(p => [p[0], p[1]])), heightReference: HeightReference.CLAMP_TO_GROUND, width: dripBandWidth(spacing), material: Color.fromCssColorString("#293e28").withAlpha(dripOpacity(spacing)) } }));
    }
  }
  for (const feature of design.features) {
    const props = feature.properties;
    if (!isSprinklerPoint(props, feature.geometry?.type ?? "") || feature.geometry?.type !== "Point") continue;
    const tipo = resolveSprinkler(settings, String(props?.bloque ?? ""), String(props?.handle ?? ""));
    if (!tipo || tipo === "goteo") continue;
    const [lon, lat] = feature.geometry.coordinates;
    if (!Number.isFinite(lon) || !Number.isFinite(lat)) continue;
    const sector = resolveSector(props), origin = Cartographic.fromDegrees(lon, lat);
    const ground = viewer.scene.globe.getHeight(origin) ?? 0;
    const matrix = Transforms.eastNorthUpToFixedFrame(Cartesian3.fromDegrees(lon, lat, ground));
    const point = (angle: number, distance: number, radius: number) => {
      const a = CesiumMath.toRadians(angle);
      return Matrix4.multiplyByPoint(matrix, new Cartesian3(Math.cos(a) * distance, Math.sin(a) * distance, curtainHeight(radius, distance)), new Cartesian3());
    };
    const layer = typeof props?.capa === "string" ? props.capa : "Sin capa";
    const visible = new CallbackProperty(() => layers.get(layer)?.show ?? true, false);
    const addCurtain = (radius: number, angles: () => [number, number], cascade: boolean, sections = 1) => {
      const radial = 12;
      for (let k = 0; k < sections; k++) for (let j = 0; j < radial; j++) {
        const hierarchy = new CallbackProperty(() => {
          const [first, last] = angles(), start = first + (last - first) * k / sections, end = first + (last - first) * (k + 1) / sections, count = Math.max(1, Math.ceil((end - start) / 8));
          const positions: Cartesian3[] = [];
          for (let i = 0; i <= count; i++) positions.push(point(start + (end - start) * i / count, radius * j / radial, radius));
          for (let i = count; i >= 0; i--) positions.push(point(start + (end - start) * i / count, radius * (j + 1) / radial, radius));
          return new PolygonHierarchy(positions);
        }, false);
        const color = cascade ? new CallbackProperty(() => Color.fromCssColorString("#66bde5").withAlpha(0.25 + 0.15 * (0.5 + 0.5 * Math.sin(j * 2 - Date.now() / 250))), false) : Color.fromCssColorString("#66bde5").withAlpha(0.32);
        state.entities.push(viewer.entities.add({ polygon: { show: visible, hierarchy, perPositionHeight: true, material: new ColorMaterialProperty(color), arcType: ArcType.NONE } }));
      }
    };
    if (tipo === "aspersor" || tipo === "inundador") addCurtain(sector.radius, () => [sector.start, sector.end], tipo === "inundador", Math.ceil((sector.end - sector.start) / 45));
    else if (tipo === "rotor") {
    const mesh = buildRotorMesh(sector.radius, 24);
    const positions = new CallbackProperty(() => {
      const angle = CesiumMath.toRadians(sweepCenter(sector, 8, Date.now() / 8000));
      const result: Cartesian3[] = [];
      for (let i = 0; i < mesh.positions.length; i += 6) {
        const d = mesh.positions[i], height = mesh.positions[i + 5];
        result.push(Matrix4.multiplyByPoint(matrix, new Cartesian3(Math.cos(angle) * d, Math.sin(angle) * d, height), new Cartesian3()));
      }
      return result;
    }, false);
    state.entities.push(viewer.entities.add({ wall: {
      show: visible, positions, minimumHeights: Array(mesh.positions.length / 6).fill(ground),
      material: new ColorMaterialProperty(Color.fromCssColorString("#66bde5").withAlpha(0.32)),
    } }));
  }
    else for (const jet of jetPlan(sector.radius)) addCurtain(jet.radius, () => { const width = sweepWidth(sector, 2), center = sweepCenter(sector, width, Date.now() / 8000 + jet.phase); return [center - width / 2, center + width / 2]; }, false);
  }
}

export function setLayerVisible(name: string, visible: boolean): void {
  const source = layers.get(name);
  if (source) source.show = visible;
}

/**
 * Cambia el modo de visualización del visor entre 2D y 3D.
 * En modo 3D carga el terrain provider del proyecto y aplica
 * clampToGround a las entidades del diseño.
 * Volver a 2D restaura el elipsoide plano sin terreno.
 *
 * @param linesAlwaysVisible - Controla scene.globe.depthTestAgainstTerrain:
 *   false → las líneas se muestran siempre encima del terreno.
 *   true  → las líneas se ocultan detrás del terreno.
 */
export function setViewMode(
  viewer: Viewer,
  mode: "2D" | "3D",
  projectId: number,
  linesAlwaysVisible: boolean,
  bounds: Bounds | null = null
): void {
  viewIs3D.set(viewer, mode === "3D");
  const rectangle = bounds ? Rectangle.fromDegrees(...bounds) : undefined;
  if (mode === "3D") {
    viewer.scene.morphTo3D(0);
    // Cargar el terrain provider del proyecto
    const provider = createTerrainProvider(projectId);
    viewer.terrainProvider = provider;
    // Profundidad contra terreno: false → líneas siempre visibles
    viewer.scene.globe.depthTestAgainstTerrain = !linesAlwaysVisible;
    if (rectangle) frame3D(viewer, rectangle);
  } else {
    // Restaurar modo 2D
    viewer.scene.morphTo2D(0);
    viewer.terrainProvider = new EllipsoidTerrainProvider();
    viewer.scene.globe.depthTestAgainstTerrain = false;
    if (rectangle) viewer.camera.flyTo({ destination: rectangle, duration: 0 });
  }
  const collection = lastDesign.get(viewer);
  if (collection) showDesign(viewer, collection);
  const sprinklerState = sprinklerStates.get(viewer);
  if (sprinklerState) updateSprinklers(viewer, sprinklerState.settings, sprinklerState.enabled);
}

/**
 * Descarta las alturas cacheadas del terreno (p. ej. al cambiar de vuelo) si el visor está en 3D.
 */
export function refreshTerrain(viewer: Viewer, projectId: number): void {
  if (viewIs3D.get(viewer)) viewer.terrainProvider = createTerrainProvider(projectId);
}

/**
 * Actualiza el interruptor "líneas siempre visibles" sin cambiar el modo.
 */
export function setLinesAlwaysVisible(viewer: Viewer, alwaysVisible: boolean): void {
  if (viewer.scene.mode === SceneMode.SCENE3D) {
    viewer.scene.globe.depthTestAgainstTerrain = !alwaysVisible;
  }
}
