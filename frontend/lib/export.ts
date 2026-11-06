type Cell = string | number | boolean | null | undefined;

const escape = (v: Cell) => {
  const s = String(v ?? "");
  return /[",\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
};

/** Save rows as a CSV file (with a BOM so Excel reads UTF-8). */
export function downloadCsv(filename: string, rows: Cell[][]) {
  const blob = new Blob(["﻿" + rows.map((r) => r.map(escape).join(",")).join("\r\n")], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}
