import {
  Cartesian2,
  Cartesian3,
  Color,
  ColorMaterialProperty,
  ConstantProperty,
  GeoJsonDataSource,
  ImageryLayer,
  Ion,
  LabelGraphics,
  LabelStyle,
  PointGraphics,
  PolylineGraphics,
  Rectangle,
  Resource,
  SceneMode,
  UrlTemplateImageryProvider,
  VerticalOrigin,
  Viewer,
} from "cesium";
import type { FeatureCollection, GeoJsonProperties } from "geojson";
import type { Bounds } from "./api";
import { groupByLayer, styleFor } from "./layers";

let layers = new Map<string, GeoJsonDataSource>();
const orthoLayers = new WeakMap<Viewer, ImageryLayer>();
const viewerErrors = new WeakMap<Viewer, HTMLElement>();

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
  viewer.camera.flyTo({ destination: rectangle });
}

export function showDesign(viewer: Viewer, collection: FeatureCollection): void {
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
        }
        if (entity.polygon && style.fill) {
          entity.polygon.material = new ColorMaterialProperty(Color.fromCssColorString(style.fill));
          entity.polygon.outline = new ConstantProperty(false);
          const positions: Cartesian3[] = entity.polygon.hierarchy?.getValue(time)?.positions ?? [];
          if (positions.length) {
            entity.polyline = new PolylineGraphics({
              positions: [...positions, positions[0]],
              width: style.width,
              material: color,
            });
          }
        }
        if (style.marker === "punto" && entity.position) {
          entity.billboard = undefined;
          entity.point = new PointGraphics({ color, pixelSize: 8 });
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

export function setLayerVisible(name: string, visible: boolean): void {
  const source = layers.get(name);
  if (source) source.show = visible;
}
