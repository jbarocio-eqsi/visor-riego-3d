import { describe, expect, it } from "vitest";
import { densify, distanceMeters, smoothProfile, type LonLat } from "./profile";

describe("densify", () => {
  it("retains endpoints and bends and limits the spacing in meters", () => {
    const coords: LonLat[] = [[-99, 20], [-98.9999, 20], [-98.9999, 20.00006]];
    const points = densify(coords, 2);
    expect(points[0]).toEqual(coords[0]);
    expect(points).toContainEqual(coords[1]);
    expect(points.at(-1)).toEqual(coords[2]);
    for (let i = 1; i < points.length; i++) {
      expect(distanceMeters(points[i - 1], points[i])).toBeLessThanOrEqual(2);
    }
  });
});

describe("smoothProfile", () => {
  it("reduces alternating 3 m peaks while retaining endpoints", () => {
    const distances = Array.from({ length: 51 }, (_, i) => 2 * i);
    const heights = distances.map((_, i) => i % 2 ? -3 : 3);
    const result = smoothProfile(distances, heights);
    expect(result).toHaveLength(heights.length);
    expect(result[0]).toBe(heights[0]);
    expect(result.at(-1)).toBe(heights.at(-1));
    expect(Math.max(...result.slice(1, -1).map(Math.abs))).toBeLessThan(1);
  });

  it("preserves a linear slope with irregular spacing and missing heights", () => {
    const distances = [0, 1, 3, 8, 12, 15, 18];
    const ramp = distances.map(d => 50 + d / 2);
    const heights = [...ramp];
    heights[2] = NaN;
    heights[4] = Infinity;
    expect(smoothProfile(distances, heights)).toEqual(ramp);
  });

  it("sets the averaging window by distance", () => {
    expect(smoothProfile([0, 2, 4, 30, 32], [0, 6, 0, 8, 0], 6)).toEqual([0, 2, 3, 4, 0]);
  });
});
