import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
import path from "node:path";
import { renderToStaticMarkup } from "react-dom/server";
import { Pipeline } from "@/components/pipeline";
import { EvidencePanel } from "@/components/evidence";
import { Badge, Value } from "@/components/ui";
import { job, side } from "./fixtures";
import type { Stage } from "@/lib/types";

const running: Stage = {
  stage: "PADDLE_OCR",
  status: "RUNNING",
  role: "structural",
  started_at: 100,
  execution_kind: "FRESH_INFERENCE",
};
afterEach(() => vi.useRealTimers());
describe("backend-driven execution journal", () => {
  it("preserves the backend plan order rather than imposing a visual sequence", () => {
    const { container } = render(
      <Pipeline
        job={{
          ...job,
          planned_stages: {
            structural: [
              "SOURCE_VALIDATION",
              "EVIDENCE_EXTRACTION",
              "GEMINI_VISUAL",
            ],
          },
        }}
        stages={[]}
      />,
    );
    expect(
      Array.from(container.querySelectorAll(".stage-heading strong")).map(
        (x) => x.textContent,
      ),
    ).toEqual(["Source Validation", "Evidence Extraction", "Gemini Visual"]);
    expect(screen.getAllByText("Queued")).toHaveLength(3);
    expect(screen.queryByRole("progressbar")).toBeNull();
  });
  it("updates elapsed time only from a running server timestamp", () => {
    vi.useFakeTimers();
    vi.setSystemTime(105000);
    const { rerender, container } = render(
      <Pipeline job={{ ...job, status: "RUNNING" }} stages={[running]} />,
    );
    expect(screen.getByText("5 s elapsed")).toBeInTheDocument();
    expect(container.querySelector('[aria-current="step"]')).toHaveAttribute(
      "data-state",
      "RUNNING",
    );
    act(() => vi.advanceTimersByTime(2000));
    expect(screen.getByText("7 s elapsed")).toBeInTheDocument();
    rerender(
      <Pipeline
        job={job}
        stages={[
          {
            ...running,
            status: "SUCCEEDED",
            runtime_seconds: 7.23,
            finished_at: 107.23,
          },
        ]}
      />,
    );
    expect(screen.queryByText(/s elapsed/)).toBeNull();
    expect(screen.getByText("7.23 s")).toBeInTheDocument();
    expect(container.querySelector(".stage-active")).toBeNull();
  });
  it("does not invent a timer for a missing timestamp", () => {
    render(
      <Pipeline job={job} stages={[{ ...running, started_at: undefined }]} />,
    );
    expect(screen.queryByText(/s elapsed/)).toBeNull();
  });
  it.each([
    "FAILED",
    "INTERRUPTED",
    "NOT_AUTHORIZED",
    "DEFERRED",
    "SKIPPED_BY_ROUTING",
    "REVIEW_REQUIRED",
    "PARTIAL",
    "NOT_APPLICABLE",
  ])("renders %s honestly without a success indicator", (status) => {
    const { container } = render(
      <Pipeline
        job={job}
        stages={[{ stage: "GEMINI_VISUAL", role: "structural", status }]}
      />,
    );
    expect(container.querySelector(`[data-state="${status}"]`)).not.toBeNull();
    expect(container.querySelector(".stage-success")).toBeNull();
    expect(container.querySelector(".stage-active")).toBeNull();
    expect(screen.queryByRole("progressbar")).toBeNull();
    if (status === "NOT_AUTHORIZED")
      expect(screen.getByText(/Provider not executed/)).toBeInTheDocument();
  });
  it("makes technical reader details inspectable without exposing internal configuration", () => {
    render(
      <Pipeline
        job={job}
        stages={[
          {
            ...running,
            model: {
              engine: "Paddle",
              engine_version: "test",
              private_key: "DO_NOT_RENDER",
            },
            source_token_ids: ["synthetic-token"],
          },
        ]}
      />,
    );
    expect(
      screen.getByText("Stage details").closest("details"),
    ).not.toHaveAttribute("open");
    expect(screen.getByText("Paddle · test")).toBeInTheDocument();
    expect(screen.queryByText("DO_NOT_RENDER")).toBeNull();
  });
  it("keeps the live announcement stable across elapsed ticks", () => {
    vi.useFakeTimers();
    vi.setSystemTime(105000);
    render(<Pipeline job={{ ...job, status: "RUNNING" }} stages={[running]} />);
    const announcement = screen.getByRole("status").textContent;
    act(() => vi.advanceTimersByTime(1000));
    expect(screen.getByRole("status").textContent).toBe(announcement);
  });
  it("explains grounded and review-only statuses separately", () => {
    render(
      <>
        <Badge value="FOUND" />
        <Badge value="VISUAL_PROPOSAL_ONLY" />
        <Badge value="ABSTAIN" />
      </>,
    );
    expect(screen.getByText("Found")).toHaveAttribute(
      "title",
      expect.stringContaining(
        "Engineering applicability still requires human review",
      ),
    );
    expect(screen.getByText("Visual Proposal Only")).toHaveAttribute(
      "title",
      expect.stringContaining("not confirmed"),
    );
    expect(screen.getByText("Abstain")).toHaveAttribute(
      "title",
      expect.stringContaining("do not support"),
    );
  });
  it("keeps complex values behind expandable details without inventing normalization", () => {
    render(<Value value={{ raw: "2–4", unit: null }} />);
    expect(
      screen.getByText("Inspect structured value").closest("details"),
    ).not.toHaveAttribute("open");
    expect(screen.getByText(/"unit": null/)).toBeInTheDocument();
  });
  it("supports keyboard navigation of evidence and reader tabs", () => {
    render(<EvidencePanel side={side} onSelect={vi.fn()} />);
    const evidence = screen.getByRole("tab", { name: "Evidence" });
    evidence.focus();
    fireEvent.keyDown(evidence, { key: "ArrowRight" });
    expect(
      screen.getByRole("tab", { name: "Reader observations" }),
    ).toHaveFocus();
    expect(screen.getByRole("tabpanel")).toHaveAttribute(
      "aria-labelledby",
      screen.getByRole("tab", { name: "Reader observations" }).id,
    );
    const native = screen.getByRole("tab", { name: /Native \(/ });
    native.focus();
    fireEvent.keyDown(native, { key: "End" });
    expect(screen.getByRole("tab", { name: /Gemini \(/ })).toHaveFocus();
    expect(
      screen.getByText(/Gemini not executed or not authorized/),
    ).toBeInTheDocument();
  });
  it("provides reduced-motion CSS for all animations and avoids positional viewer animation", () => {
    const css = readFileSync(path.resolve("app/globals.css"), "utf8");
    expect(css).toMatch(/prefers-reduced-motion: reduce/);
    expect(css).toContain("animation: none !important");
    expect(css).toContain(".stage-active .stage-indicator");
    expect(css).not.toMatch(/\.registered-outline[^}]*animation:/);
  });
});

// Explicit opt-in generates an isolated component review fixture, never an application route.
// No sample documents, API calls or model results are used here.
it("can generate clearly labelled synthetic running-state review HTML", () => {
  const markup = renderToStaticMarkup(
    <main>
      <div className="page-heading">
        <div className="eyebrow">
          SYNTHETIC COMPONENT TEST · NO REAL EXTRACTION
        </div>
        <h1>Execution journal · visual test</h1>
        <p>Fixture states only. No provider request or engineering evidence.</p>
      </div>
      <div style={{ maxWidth: 680 }}>
        <Pipeline
          job={{
            ...job,
            status: "RUNNING",
            planned_stages: {
              structural: [
                "SOURCE_VALIDATION",
                "NATIVE_EXTRACTION",
                "PADDLE_OCR",
                "DOCTR_VERIFICATION",
                "GEMINI_VISUAL",
                "RESULT_VALIDATION",
              ],
            },
          }}
          stages={[
            {
              stage: "SOURCE_VALIDATION",
              role: "structural",
              status: "SUCCEEDED",
              runtime_seconds: 0.23,
            },
            {
              stage: "NATIVE_EXTRACTION",
              role: "structural",
              status: "SUCCEEDED",
              runtime_seconds: 0.08,
            },
            { ...running, started_at: undefined },
            {
              stage: "GEMINI_VISUAL",
              role: "structural",
              status: "NOT_AUTHORIZED",
              safe_reason_code: "EXACT_CROP_CONSENT_UNAVAILABLE",
            },
          ]}
        />
      </div>
    </main>,
  );
  expect(markup).toContain("SYNTHETIC COMPONENT TEST");
  if (process.env.TRACE_C_VISUAL_FIXTURES) {
    mkdirSync(process.env.TRACE_C_VISUAL_FIXTURES, {
      recursive: true,
      mode: 0o700,
    });
    writeFileSync(
      path.join(process.env.TRACE_C_VISUAL_FIXTURES, "synthetic-running.html"),
      markup,
      { mode: 0o600 },
    );
  }
});
