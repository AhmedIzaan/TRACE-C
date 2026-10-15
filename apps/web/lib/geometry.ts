import type { Box, Point } from "./types";
export const rectangle = (b: Box): Point[] => [
  [b[0], b[1]],
  [b[2], b[1]],
  [b[2], b[3]],
  [b[0], b[3]],
];
export function toPixels(
  points: Point[],
  scaleX: number,
  scaleY: number,
  origin: Point = [0, 0],
): Point[] {
  return points.map(([x, y]) => [
    x * scaleX - origin[0],
    y * scaleY - origin[1],
  ]);
}
export const pointString = (points: Point[]) =>
  points.map((p) => p.join(",")).join(" ");
export function bounds(points: Point[]): Box {
  return [
    Math.min(...points.map((p) => p[0])),
    Math.min(...points.map((p) => p[1])),
    Math.max(...points.map((p) => p[0])),
    Math.max(...points.map((p) => p[1])),
  ];
}
export function focusScroll(
  points: Point[],
  scale: number,
  width: number,
  height: number,
) {
  const b = bounds(points);
  return {
    left: Math.max(0, ((b[0] + b[2]) / 2) * scale - width / 2),
    top: Math.max(0, ((b[1] + b[3]) / 2) * scale - height / 2),
  };
}
/** Fit both axes; portrait pages must not be silently cropped by width-only fitting. */
export function fitPageScale(
  width: number,
  height: number,
  viewportWidth: number,
  viewportHeight: number,
) {
  return Math.min(viewportWidth / width, viewportHeight / height);
}
