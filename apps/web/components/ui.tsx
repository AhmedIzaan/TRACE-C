import type { ReactNode } from "react";
import { label } from "@/lib/api";
export function Badge({ value }: { value: string }) {
  const color =
    value === "RUNNING"
      ? "active"
      : /FAIL|ABSTAIN|INTERRUPT|CANCEL/.test(value)
        ? "bad"
        : /REVIEW|PARTIAL|DEFER|AMBIG|NOT_AUTH/.test(value)
          ? "warn"
          : /SUCCE|COMPLETE|FOUND|VALID/.test(value)
            ? "good"
            : "neutral";
  const explanations: Record<string, string> = {
    FOUND:
      "Software-validated source grounding. Engineering applicability still requires human review.",
    REVIEW_REQUIRED: "A proposal requiring independent human/source review.",
    VISUAL_PROPOSAL_ONLY:
      "Model interpretation only; not confirmed engineering evidence.",
    ABSTAIN: "The available observations do not support a grounded conclusion.",
    AMBIGUOUS: "Competing interpretations remain unresolved.",
    NOT_AUTHORIZED:
      "The provider did not execute. Required prior server-side authorization is unavailable.",
    SKIPPED_BY_ROUTING:
      "The backend routing policy did not execute this stage.",
    DEFERRED: "The backend deferred this stage; it has not succeeded.",
    PARTIAL:
      "Only part of the requested work completed. Review individual stage outcomes.",
  };
  return (
    <span className={"badge " + color} title={explanations[value]}>
      {label(value)}
    </span>
  );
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
    <div aria-label="Loading workspace" role="status" className="skeletons">
      <span className="sr-only">Loading workspace…</span>
      {[0, 1, 2].map((i) => (
        <div className="skeleton" key={i} />
      ))}
    </div>
  );
}
export function Value({ value }: { value: unknown }) {
  return (
    <>
      {value == null ? (
        "Not recorded"
      ) : typeof value === "object" ? (
        <details className="structured-value">
          <summary>Inspect structured value</summary>
          <pre>{JSON.stringify(value, null, 2)}</pre>
        </details>
      ) : (
        String(value)
      )}
    </>
  );
}
