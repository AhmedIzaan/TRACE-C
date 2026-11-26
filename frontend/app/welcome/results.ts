/** Measured results from real pilots, shown on /welcome only when this list is not empty. Each one needs a real source: what was measured, on how many applications, where and when. Until a pilot has produced
 * measurements, leave it empty: the page then says plainly that accuracy and time saved have not been measured yet. Do not put estimates, targets or test-project scores here. */
export type Result = { value: string; label: string; source: string };
export const RESULTS: Result[] = [];
