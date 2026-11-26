export const PROFILE_STEP_METERS = 2;
const PROFILE_WINDOW_METERS = 25;
const METERS_PER_DEGREE = 6378137 * Math.PI / 180;

export type LonLat = [number, number];

export function distanceMeters(a: LonLat, b: LonLat): number {
  const latitude = (a[1] + b[1]) * Math.PI / 360;
  return METERS_PER_DEGREE * Math.hypot((b[0] - a[0]) * Math.cos(latitude), b[1] - a[1]);
}

export function densify(coords: LonLat[], stepMeters = PROFILE_STEP_METERS): LonLat[] {
  if (!(stepMeters > 0 && Number.isFinite(stepMeters))) throw new RangeError("Invalid profile step");
  if (!coords.length) return [];
  const points = [coords[0]];
  for (let i = 1; i < coords.length; i++) {
    const a = coords[i - 1];
    const b = coords[i];
    const count = Math.ceil(distanceMeters(a, b) / stepMeters);
    for (let j = 1; j < count; j++) {
      const t = j / count;
      points.push([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]);
    }
    points.push(b);
  }
  return points;
}

export function smoothProfile(distances: number[], heights: number[], windowMeters = PROFILE_WINDOW_METERS): number[] {
  const first = heights.findIndex(Number.isFinite);
  if (first < 0 || windowMeters <= 0) return heights.slice();
  let last = heights.length - 1;
  while (!Number.isFinite(heights[last])) last--;
  // Promediar las desviaciones de la pendiente conserva las rampas incluso en ventanas parciales.
  const span = distances[last] - distances[first];
  const slope = span > 0 ? (heights[last] - heights[first]) / span : 0;
  const trend = (i: number) => heights[first] + slope * (distances[i] - distances[first]);
  let left = 0, right = 0, count = 0, sum = 0;
  return heights.map((height, i) => {
    while (right < heights.length && distances[right] <= distances[i] + windowMeters / 2) {
      if (Number.isFinite(heights[right])) {
        sum += heights[right] - trend(right);
        count++;
      }
      right++;
    }
    while (left < right && distances[left] < distances[i] - windowMeters / 2) {
      if (Number.isFinite(heights[left])) {
        sum -= heights[left] - trend(left);
        count--;
      }
      left++;
    }
    if (i === 0 || i === heights.length - 1 || !count) return height;
    return trend(i) + sum / count;
  });
}
