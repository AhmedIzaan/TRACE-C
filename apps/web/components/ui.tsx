import type { ReactNode } from "react";
import { label } from "@/lib/api";
export function Badge({ value }: { value: string }) {
  const color = /FAIL|ABSTAIN|INTERRUPT|CANCEL/.test(value)
    ? "bad"
    : /REVIEW|PARTIAL|DEFER|AMBIG|NOT_AUTH/.test(value)
      ? "warn"
      : /SUCCE|COMPLETE|FOUND|VALID/.test(value)
        ? "good"
        : "neutral";
  return <span className={"badge " + color}>{label(value)}</span>;
}
export function Notice({
  children,
  error = false,
}: {
  children: ReactNode;
  error?: boolean;
}) {
  return (
    <div
      role={error ? "alert" : "status"}
      className={"notice " + (error ? "error" : "")}
    >
      {children}
    </div>
  );
}
export function Loading() {
  return (
    <div aria-label="Loading workspace" className="skeletons">
      {[0, 1, 2].map((i) => (
        <div className="skeleton" key={i} />
      ))}
    </div>
  );
}
export function Value({ value }: { value: unknown }) {
  return (
    <>
      {value == null
        ? "Not recorded"
        : typeof value === "object"
          ? JSON.stringify(value)
          : String(value)}
    </>
  );
}
