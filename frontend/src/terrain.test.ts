import { describe, expect, it } from "vitest";
import { decodeTerrainRgb, flatHeights, meanHeight, resampleHeights } from "./terrain";

describe("decodeTerrainRgb", () => {
  it("(0,0,0) da -10000 m", () => {
    // -10000 + (0*65536 + 0*256 + 0) * 0.1 = -10000
    expect(decodeTerrainRgb(0, 0, 0)).toBeCloseTo(-10000, 5);
  });

  it("decodifica 100 m correctamente", () => {
    // -10000 + X * 0.1 = 100  => X = 101000
    // 101000 = R*65536 + G*256 + B
    // R = floor(101000 / 65536) = 1, resto = 101000 - 65536 = 35464
    // G = floor(35464 / 256) = 138, resto = 35464 - 138*256 = 136
    // B = 136
    const r = 1, g = 138, b = 136;
    const expected = -10000 + (r * 65536 + g * 256 + b) * 0.1;
    expect(decodeTerrainRgb(r, g, b)).toBeCloseTo(expected, 5);
    expect(decodeTerrainRgb(r, g, b)).toBeCloseTo(100.0, 1);
  });

  it("el máximo (R=255,G=255,B=255) da la altura máxima correcta", () => {
    const expected = -10000 + (255 * 65536 + 255 * 256 + 255) * 0.1;
    expect(decodeTerrainRgb(255, 255, 255)).toBeCloseTo(expected, 5);
  });

  it("(1,134,160) da exactamente 0 m", () => {
    // R=1, G=134, B=160 => debe dar exactamente 0 m
    // 1*65536 + 134*256 + 160 = 65536 + 34304 + 160 = 100000
    // -10000 + 100000 * 0.1 = -10000 + 10000 = 0
    expect(decodeTerrainRgb(1, 134, 160)).toBeCloseTo(0, 5);
  });
});

describe("resampleHeights", () => {
  it("mantiene la altura de una tesela de color constante", () => {
    const rgba = new Uint8ClampedArray(256 * 256 * 4);
    for (let i = 0; i < rgba.length; i += 4) {
      rgba.set([1, 138, 136, 255], i);
    }
    const heights = resampleHeights(rgba, 256, 65, 65);
    expect(heights).toHaveLength(65 * 65);
    expect(heights.every(value => value === 100)).toBe(true);
  });

  it("conserva las cuatro esquinas de la tesela en el mismo orden", () => {
    const size = 256;
    const rgba = new Uint8ClampedArray(size * size * 4);
    rgba.set([1, 134, 160, 255], 0);
    rgba.set([1, 134, 170, 255], (size - 1) * 4);
    rgba.set([1, 134, 180, 255], (size - 1) * size * 4);
    rgba.set([1, 134, 190, 255], (size * size - 1) * 4);

    const heights = resampleHeights(rgba, size, 65, 65);
    expect([heights[0], heights[64], heights[64 * 65], heights[65 * 65 - 1]])
      .toEqual([0, 1, 2, 3]);
  });

  it("una rampa horizontal da alturas crecientes en cada fila", () => {
    const size = 8;
    const rgba = new Uint8ClampedArray(size * size * 4);
    for (let pixel = 0; pixel < size * size; pixel++) {
      rgba.set([1, 134, 160 + 10 * (pixel % size), 255], pixel * 4);
    }
    const heights = resampleHeights(rgba, size, 4, 3);
    for (let row = 0; row < 3; row++) {
      expect(Array.from(heights.subarray(row * 4, (row + 1) * 4))).toEqual([0, 2, 5, 7]);
    }
  });
});

describe("meanHeight", () => {
  it("calcula la media aritmética conocida", () => {
    expect(meanHeight(new Float32Array([1, 2, 3, 6]))).toBeCloseTo(3, 5);
  });

  it("un arreglo vacío da 0", () => {
    expect(meanHeight(new Float32Array(0))).toBe(0);
  });

  it("si la media no es finita da 0", () => {
    expect(meanHeight(new Float32Array([1, NaN, 3]))).toBe(0);
    expect(meanHeight(new Float32Array([Infinity, 1]))).toBe(0);
  });
});

describe("flatHeights", () => {
  it("devuelve un arreglo del tamaño width*height", () => {
    const flat = flatHeights(65, 65, 1500);
    expect(flat).toBeInstanceOf(Float32Array);
    expect(flat).toHaveLength(65 * 65);
  });

  it("todas las alturas valen el valor indicado", () => {
    const flat = flatHeights(4, 3, 1500);
    expect(flat.every(value => value === 1500)).toBe(true);
  });

  it("un valor no finito se sustituye por 0", () => {
    expect(flatHeights(2, 2, NaN).every(value => value === 0)).toBe(true);
    expect(flatHeights(2, 2, Infinity).every(value => value === 0)).toBe(true);
  });
});
