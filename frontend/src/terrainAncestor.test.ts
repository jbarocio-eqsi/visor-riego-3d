import { expect, it } from "vitest";
import { resampleAncestor, resampleHeights } from "./terrain";

it("recorta y remuestrea los cuadrantes de una tesela ancestro sin discontinuidades", () => {
  const data = new Uint8ClampedArray(5 * 5 * 4);
  for (let y = 0; y < 5; y++) for (let x = 0; x < 5; x++) {
    const value = 100000 + 10 * (x + 5 * y);
    data.set([value >> 16, (value >> 8) & 255, value & 255, 255], (y * 5 + x) * 4);
  }
  const nw = resampleAncestor(data, 5, 3, 3, 0, 0, 1);
  const se = resampleAncestor(data, 5, 3, 3, 1, 1, 1);
  expect(Array.from(nw)).toEqual([0, 1, 2, 5, 6, 7, 10, 11, 12]);
  expect(Array.from(se)).toEqual([12, 13, 14, 17, 18, 19, 22, 23, 24]);
  const deep = resampleAncestor(data, 5, 3, 3, 3, 2, 2);
  expect([deep[0], deep[8]]).toEqual([13, 19]);
});

it("con levels=0 equivale a resampleHeights", () => {
  const size = 256;
  const data = new Uint8ClampedArray(size * size * 4);
  for (let i = 0; i < size * size; i++) {
    const value = 100000 + 7 * i;
    data.set([(value >> 16) & 255, (value >> 8) & 255, value & 255, 255], i * 4);
  }
  expect(Array.from(resampleAncestor(data, size, 65, 65, 5, 7, 0))).toEqual(Array.from(resampleHeights(data, size, 65, 65)));
});

it("las esquinas de los cuatro hijos coinciden con las de la tesela padre y entre sí", () => {
  const size = 9;
  const data = new Uint8ClampedArray(size * size * 4);
  for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
    const value = 100000 + 10 * (x + 3 * y); // altura = x + 3y (gradiente lineal)
    data.set([value >> 16, (value >> 8) & 255, value & 255, 255], (y * size + x) * 4);
  }
  const w = 5;
  const parent = resampleHeights(data, size, w, w);
  const child = (cx: number, cy: number) => resampleAncestor(data, size, w, w, cx, cy, 1);
  const nw = child(0, 0), ne = child(1, 0), sw = child(0, 1), se = child(1, 1);
  const at = (a: Float32Array, c: number, r: number) => a[r * w + c]!;
  expect(at(nw, 0, 0)).toBeCloseTo(at(parent, 0, 0), 3);
  expect(at(ne, w - 1, 0)).toBeCloseTo(at(parent, w - 1, 0), 3);
  expect(at(sw, 0, w - 1)).toBeCloseTo(at(parent, 0, w - 1), 3);
  expect(at(se, w - 1, w - 1)).toBeCloseTo(at(parent, w - 1, w - 1), 3);
  // bordes compartidos entre hijos vecinos
  for (let i = 0; i < w; i++) {
    expect(at(nw, w - 1, i)).toBeCloseTo(at(ne, 0, i), 3);
    expect(at(nw, i, w - 1)).toBeCloseTo(at(sw, i, 0), 3);
  }
  // el centro del padre es la esquina común de los cuatro hijos
  expect(at(nw, w - 1, w - 1)).toBeCloseTo(at(se, 0, 0), 3);
  expect(at(se, 0, 0)).toBeCloseTo(at(parent, 2, 2), 3);
});
