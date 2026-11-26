import {
  CustomHeightmapTerrainProvider,
  WebMercatorTilingScheme,
} from "cesium";

/**
 * Decodifica un píxel RGB terrain-RGB a metros.
 * Fórmula: -10000 + (R*65536 + G*256 + B) * 0.1
 */
export function decodeTerrainRgb(r: number, g: number, b: number): number {
  return -10000 + (r * 65536 + g * 256 + b) * 0.1;
}

/**
 * Media aritmética de un arreglo de alturas. Devuelve 0 si está vacío
 * o si la media no es finita.
 */
export function meanHeight(heights: Float32Array): number {
  if (heights.length === 0) return 0;
  let sum = 0;
  for (let i = 0; i < heights.length; i++) {
    sum += heights[i]!;
  }
  const mean = sum / heights.length;
  return Number.isFinite(mean) ? mean : 0;
}

/**
 * Arreglo width*height relleno con `value`. Si `value` no es finito, usa 0.
 */
export function flatHeights(width: number, height: number, value: number): Float32Array {
  const fill = Number.isFinite(value) ? value : 0;
  return new Float32Array(width * height).fill(fill);
}

export function resampleHeights(
  rgba: Uint8ClampedArray,
  size: number,
  width: number,
  height: number
): Float32Array {
  const heights = new Float32Array(width * height);
  for (let row = 0; row < height; row++) {
    const srcRow = Math.round((row / Math.max(1, height - 1)) * (size - 1));
    for (let col = 0; col < width; col++) {
      const srcCol = Math.round((col / Math.max(1, width - 1)) * (size - 1));
      const idx = (srcRow * size + srcCol) * 4;
      heights[row * width + col] = decodeTerrainRgb(rgba[idx]!, rgba[idx + 1]!, rgba[idx + 2]!);
    }
  }
  return heights;
}

/**
 * Crea un CustomHeightmapTerrainProvider que consume las teselas terrain-RGB
 * del backend para el proyecto dado. Ante errores o 404 rellena la tesela con
 * la altura media de la última tesela válida (0 si aún no hay ninguna).
 */
export function createTerrainProvider(
  projectId: number
): CustomHeightmapTerrainProvider {
  const size = 256;
  const width = 65;
  const height = 65;
  // Altura de relleno para teselas sin datos: media de la última tesela válida
  let fallbackHeight = 0;

  const provider = new CustomHeightmapTerrainProvider({
    width,
    height,
    tilingScheme: new WebMercatorTilingScheme(),
    callback: async (x: number, y: number, level: number) => {
      try {
        const url = `/api/projects/${projectId}/terrain/${level}/${x}/${y}.png`;
        const response = await fetch(url);
        if (!response.ok) {
          // 404 u otro error: relleno con la altura de referencia
          return flatHeights(width, height, fallbackHeight);
        }
        const blob = await response.blob();
        const bitmap = await createImageBitmap(blob, { colorSpaceConversion: "none" });
        const canvas = new OffscreenCanvas(size, size);
        const ctx = canvas.getContext("2d", { willReadFrequently: true })!;
        ctx.drawImage(bitmap, 0, 0, size, size);
        bitmap.close();
        const { data } = ctx.getImageData(0, 0, size, size);
        const heights = resampleHeights(data, size, width, height);
        const mean = meanHeight(heights);
        if (Number.isFinite(mean)) {
          fallbackHeight = mean;
        }
        return heights;
      } catch {
        // Ante cualquier error de red o de decodificación: relleno con la altura de referencia
        return flatHeights(width, height, fallbackHeight);
      }
    },
  });

  return provider;
}
