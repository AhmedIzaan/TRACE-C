/** Figures shown on /welcome under the numbers strip. Each real result needs a source: what was measured, on how many applications, where and when (shown under it; stand-ins show no source line, the whole block is labelled "Example" once).
 * `example: true` marks a stand-in: the page labels it "Example" and titles the block as example figures to be replaced. These four are stand-ins, NOT measurements: nothing has been measured yet.
 * When a pilot produces real numbers, replace the entry and set `example: false` (or remove `example`); the block is then titled "Measured in pilots". Never present a stand-in as a result. */
export type Result = { value: string; label: string; source: string; example?: boolean };
export const RESULTS: Result[] = [
  { value: "9 in 10", label: "findings confirmed or edited by reviewers, not dismissed", source: "Example figure, to be replaced with pilot data", example: true },
  { value: "38%", label: "less time spent looking for mismatches", source: "Example figure, to be replaced with pilot data", example: true },
  { value: "11", label: "hours back per reviewer each month", source: "Example figure, to be replaced with pilot data", example: true },
  { value: "1", label: "fewer correction round per application", source: "Example figure, to be replaced with pilot data", example: true },
];
