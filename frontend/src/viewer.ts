import {
  ArcType,
  BoundingSphere,
  Entity,
  Cartesian2,
  Cartesian3,
  Matrix4,
  Matrix3,
  Geometry,
  GeometryAttribute,
  GeometryInstance,
  GeometryPipeline,
  ComponentDatatype,
  Primitive,
  PrimitiveType,
  Material,
  MaterialAppearance,
  Transforms,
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
import { resolveSprinkler, resolveSector, isSprinklerPoint, buildCurtainMesh, buildRotorMesh, sweepCenter, sweepWidth, jetPlan, findDripLines, dripBandWidth, dripOpacity, type SprinklerSetting } from "./sprinklers";

const LINE_OFFSET_METERS = 0.3;
// El proveedor local no publica un nivel máximo. En z19 su malla de 65 nodos
// tiene una separación de unos 1.2 m en el ecuador, suficiente para el paso de 2 m.
const LINE_TERRAIN_LEVEL = 19;

let layers = new Map<string, GeoJsonDataSource>();
const orthoLayers = new WeakMap<Viewer, ImageryLayer>();
const viewerErrors = new WeakMap<Viewer, HTMLElement>();
const viewIs3D = new WeakMap<Viewer, boolean>();
const lastDesign = new WeakMap<Viewer, FeatureCollection>();
type SprinklerState = { settings: SprinklerSetting[]; enabled: boolean; entities: Entity[]; spacing: number; primitives: { primitive: Primitive; layer: string }[]; removeListeners: (() => void)[] };
const sprinklerStates = new WeakMap<Viewer, SprinklerState>();
const activeSprinklerStates = new Set<SprinklerState>();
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

export function showOrtho(viewer: Viewer, projectId: number | { url: string; minimumLevel: number; maximumLevel: number }, bounds: Bounds): void {
  const rectangle = Rectangle.fromDegrees(...bounds);
  const oldLayer = orthoLayers.get(viewer);
  if (oldLayer) viewer.imageryLayers.remove(oldLayer);
  const provider = new UrlTemplateImageryProvider({
    url: typeof projectId === "number" ? new Resource({
      url: `/api/projects/${projectId}/ortho/tiles/{z}/{x}/{y}.png`,
      queryParameters: { v: Date.now() },
    }) : projectId.url,
    ...(typeof projectId === "number" ? {} : { minimumLevel: projectId.minimumLevel, maximumLevel: projectId.maximumLevel }),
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

function sprinklerGeometry(mesh: { positions: number[]; indices: number[]; st?: number[] }): Geometry {
  const positions = new Float64Array(mesh.positions);
  const geometry = new Geometry({
    attributes: {
      normal: undefined, bitangent: undefined, tangent: undefined, color: undefined,
      position: new GeometryAttribute({ componentDatatype: ComponentDatatype.DOUBLE, componentsPerAttribute: 3, values: positions }),
      st: new GeometryAttribute({ componentDatatype: ComponentDatatype.FLOAT, componentsPerAttribute: 2, values: new Float32Array(mesh.st ?? Array(mesh.positions.length / 3 * 2).fill(0)) }),
    },
    indices: new Uint32Array(mesh.indices), primitiveType: PrimitiveType.TRIANGLES,
    boundingSphere: BoundingSphere.fromVertices(positions),
  });
  return GeometryPipeline.computeNormal(geometry);
}

export function clearSprinklers(viewer: Viewer): void {
  const state = sprinklerStates.get(viewer);
  if (!state) return;
  for (const remove of state.removeListeners) remove();
  activeSprinklerStates.delete(state);
  if (!viewer.isDestroyed()) {
    for (const entity of state.entities) viewer.entities.remove(entity);
    for (const { primitive } of state.primitives) viewer.scene.primitives.remove(primitive);
  }
  state.entities = []; state.primitives = []; state.removeListeners = [];
}

export function updateSprinklers(viewer: Viewer, settings: SprinklerSetting[], enabled: boolean, spacing = sprinklerStates.get(viewer)?.spacing ?? 0.3): void {
  clearSprinklers(viewer);
  const state: SprinklerState = { settings, enabled, spacing, entities: [], primitives: [], removeListeners: [] };
  sprinklerStates.set(viewer, state);
  const design = lastDesign.get(viewer);
  if (!enabled || !viewIs3D.get(viewer) || !design) return;
  activeSprinklerStates.add(state);
  if (settings.some(s => s.tipo === "goteo")) {
    for (const coordinates of findDripLines(design)) {
      if (coordinates.length < 2) continue;
      state.entities.push(viewer.entities.add({ corridor: { positions: Cartesian3.fromDegreesArray(coordinates.flatMap(p => [p[0], p[1]])), heightReference: HeightReference.CLAMP_TO_GROUND, width: dripBandWidth(spacing), material: Color.fromCssColorString("#293e28").withAlpha(dripOpacity(spacing)) } }));
    }
  }
  const staticGroups = new Map<string, GeometryInstance[]>();
  const animated: { primitive: Primitive; base: Matrix4; inverseBase: Matrix4; transform: Matrix4; sector: { start: number; end: number; radius: number }; width: number; phase: number }[] = [];
  const cascades: Material[] = [];
  const grounds: { origin: Cartographic; height: number }[] = [];
  const addPrimitive = (instances: GeometryInstance | GeometryInstance[], layer: string, cascade = false) => {
    const material = cascade ? new Material({ fabric: { type: "WaterCascade", uniforms: { time: 0 }, source: 'czm_material czm_getMaterial(czm_materialInput input) { czm_material m = czm_getDefaultMaterial(input); m.diffuse = vec3(0.4, 0.741, 0.898); m.alpha = 0.25 + 0.15 * (0.5 + 0.5 * sin(floor(input.st.t * 12.0) * 2.0 - time)); return m; }' }, translucent: true }) : Material.fromType("Color", { color: Color.fromCssColorString("#66bde5").withAlpha(0.32) });
    const primitive = new Primitive({ geometryInstances: instances, appearance: new MaterialAppearance({ material, flat: true, faceForward: true, translucent: true, closed: false }), asynchronous: false });
    primitive.show = layers.get(layer)?.show ?? true;
    viewer.scene.primitives.add(primitive);
    state.primitives.push({ primitive, layer });
    if (cascade) cascades.push(material);
    return primitive;
  };
  for (const feature of design.features) {
    const props = feature.properties;
    if (!isSprinklerPoint(props, feature.geometry?.type ?? "") || feature.geometry?.type !== "Point") continue;
    const tipo = resolveSprinkler(settings, String(props?.bloque ?? ""), String(props?.handle ?? ""));
    if (!tipo || tipo === "goteo") continue;
    const [lon, lat] = feature.geometry.coordinates;
    if (!Number.isFinite(lon) || !Number.isFinite(lat)) continue;
    const sector = resolveSector(props), origin = Cartographic.fromDegrees(lon, lat);
    const ground = viewer.scene.globe.getHeight(origin) ?? 0;
    grounds.push({ origin, height: ground });
    const matrix = Transforms.eastNorthUpToFixedFrame(Cartesian3.fromDegrees(lon, lat, ground));
    const layer = typeof props?.capa === "string" ? props.capa : "Sin capa";
    if (tipo === "aspersor" || tipo === "inundador") {
      const geometry = sprinklerGeometry(buildCurtainMesh(sector.radius, sector.start, sector.end, Math.max(1, Math.ceil((sector.end - sector.start) / 8)), 12));
      if (tipo === "aspersor") {
        const group = staticGroups.get(layer) ?? [];
        group.push(new GeometryInstance({ geometry, modelMatrix: matrix }));
        staticGroups.set(layer, group);
      } else addPrimitive(new GeometryInstance({ geometry, modelMatrix: matrix }), layer, true);
    } else {
      const jets = tipo === "rotor" ? [{ radius: sector.radius, phase: 0 }] : jetPlan(sector.radius);
      const width = sweepWidth(sector, tipo === "rotor" ? 8 : 2);
      for (const jet of jets) {
        const mesh = tipo === "rotor" ? buildRotorMesh(jet.radius, 24) : buildCurtainMesh(jet.radius, -width / 2, width / 2, 1, 12);
        const primitive = addPrimitive(new GeometryInstance({ geometry: sprinklerGeometry(mesh), modelMatrix: matrix }), layer);
        animated.push({ primitive, base: matrix, inverseBase: Matrix4.inverseTransformation(matrix, new Matrix4()), transform: new Matrix4(), sector, width, phase: jet.phase });
      }
    }
  }
  for (const [layer, instances] of staticGroups) addPrimitive(instances, layer);
  const rotation3 = new Matrix3(), rotation4 = new Matrix4(), intermediate = new Matrix4();
  if (animated.length || cascades.length) state.removeListeners.push(viewer.scene.preRender.addEventListener(() => {
    const now = Date.now();
    for (const item of animated) {
      const angle = CesiumMath.toRadians(sweepCenter(item.sector, item.width, now / 8000 + item.phase));
      Matrix4.fromRotationTranslation(Matrix3.fromRotationZ(angle, rotation3), undefined, rotation4);
      Matrix4.multiply(item.base, rotation4, intermediate);
      item.primitive.modelMatrix = Matrix4.multiply(intermediate, item.inverseBase, item.transform);
    }
    for (const material of cascades) material.uniforms.time = now / 250;
  }));
  if (grounds.length) state.removeListeners.push(viewer.scene.globe.tileLoadProgressEvent.addEventListener(() => {
    if (grounds.some(g => {
      const height = viewer.scene.globe.getHeight(g.origin);
      return height !== undefined && Math.abs(height - g.height) > 0.01;
    })) updateSprinklers(viewer, settings, enabled, spacing);
  }));
}
export function setLayerVisible(name: string, visible: boolean): void {
  const source = layers.get(name);
  if (source) source.show = visible;
  for (const state of activeSprinklerStates) for (const item of state.primitives) if (item.layer === name) item.primitive.show = visible;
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
  projectId: number | { url: (z: number, x: number, y: number) => string; maximumLevel: number } | null,
  linesAlwaysVisible: boolean,
  bounds: Bounds | null = null
): void {
  viewIs3D.set(viewer, mode === "3D");
  const rectangle = bounds ? Rectangle.fromDegrees(...bounds) : undefined;
  if (mode === "3D") {
    viewer.scene.morphTo3D(0);
    // Cargar el terrain provider del proyecto
    const provider = projectId === null ? new EllipsoidTerrainProvider() : typeof projectId === "number" ? createTerrainProvider(projectId) : createTerrainProvider(projectId.url, projectId.maximumLevel);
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
  if (sprinklerState) updateSprinklers(viewer, sprinklerState.settings, sprinklerState.enabled, sprinklerState.spacing);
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
