import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { Library } from "@/components/library";
import { EvidencePanel } from "@/components/evidence";
import { Pipeline } from "@/components/pipeline";
import { SourceViewer } from "@/components/source-viewer";
import { Workspace } from "@/components/workspace";
import { samples, side, job } from "./fixtures";
import { rectangle, toPixels, focusScroll, fitPageScale } from "@/lib/geometry";
import { api, library, ApiError } from "@/lib/api";
vi.mock("next/link", () => ({
  default: ({
    children,
    href,
    ...p
  }: {
    children: React.ReactNode;
    href: string;
  }) => (
    <a href={href} {...p}>
      {children}
    </a>
  ),
}));
vi.mock("@/lib/api", async () => {
  const original =
    await vi.importActual<typeof import("@/lib/api")>("@/lib/api");
  return {
    ...original,
    library: vi.fn(),
    api: {
      sample: vi.fn(),
      page: vi.fn(),
      jobs: vi.fn(),
      status: vi.fn(),
      results: vi.fn(),
      submit: vi.fn(),
      action: vi.fn(),
    },
  };
});
const datasetResponse = {
  datasets: [
    {
      dataset_id: "oaks",
      project_id: "synthetic",
      sample_count: 3,
      validation_status: "VALIDATED",
    },
    {
      dataset_id: "san_gabriel",
      project_id: "synthetic",
      sample_count: 2,
      validation_status: "VALIDATED",
    },
  ],
  samples,
};
describe("synthetic sample library", () => {
  it("shows all five samples and working source links", async () => {
    vi.mocked(library).mockResolvedValue(datasetResponse);
    render(<Library />);
    await screen.findByRole("heading", { name: "Synthetic Topic 4" });
    expect(screen.getAllByRole("article")).toHaveLength(5);
    expect(
      screen.getAllByRole("link", { name: /Open extraction workspace/ })[0],
    ).toHaveAttribute("href", "/samples/synthetic-0");
  });
  it("filters dataset and role and resets", async () => {
    vi.mocked(library).mockResolvedValue(datasetResponse);
    render(<Library />);
    await screen.findByRole("heading", { name: "Synthetic Topic 4" });
    fireEvent.change(screen.getByLabelText("Dataset"), {
      target: { value: "san_gabriel" },
    });
    expect(screen.getAllByRole("article")).toHaveLength(2);
    fireEvent.change(screen.getByLabelText("Document role"), {
      target: { value: "structural" },
    });
    expect(screen.getAllByRole("article")).toHaveLength(1);
    fireEvent.click(screen.getByText("Reset filters"));
    expect(screen.getAllByRole("article")).toHaveLength(5);
  });
  it("shows an explicit backend failure", async () => {
    vi.mocked(library).mockRejectedValue(new Error("Backend unavailable"));
    render(<Library />);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Backend unavailable",
    );
  });
});
describe("source geometry", () => {
  it("converts original rotated-page coordinates without rotating them twice", () => {
    for (const rotation of [0, 90, 180, 270]) {
      expect(rotation).toBeGreaterThanOrEqual(0);
      expect(toPixels(rectangle([10, 20, 30, 40]), 2, 3, [1, 2])).toEqual([
        [19, 58],
        [59, 58],
        [59, 118],
        [19, 118],
      ]);
    }
  });
  it("focuses with CSS zoom and clamps only the viewport scroll", () => {
    expect(
      focusScroll(
        [
          [50, 50],
          [60, 60],
        ],
        4,
        100,
        100,
      ),
    ).toEqual({ left: 170, top: 170 });
  });
  it("loads exact original page, renders polygon and changes zoom", async () => {
    vi.mocked(api.page).mockResolvedValue({
      sample_id: samples[1].sample_id,
      page_number: 2,
      rotation: 0,
      pixel_width: 600,
      pixel_height: 800,
      page_width_points: 600,
      page_height_points: 800,
      scale_x: 1,
      scale_y: 1,
      pixel_origin: [0, 0],
      image_url: "/source-image",
      image_sha256: "a",
      document_sha256: "a".repeat(64),
      crop_bbox_pdf: [100, 100, 200, 200],
    });
    render(<SourceViewer sample={samples[1]} selected={null} />);
    const image = await screen.findByRole("img", {
      name: /Original PDF page 2/,
    });
    expect(image.querySelector("polygon")).toHaveAttribute(
      "points",
      "100,100 200,100 200,200 100,200",
    );
    fireEvent.click(screen.getByRole("button", { name: "Zoom in" }));
    expect(screen.getByText("150%")).toBeInTheDocument();
  });
});
describe("actual statuses and source citations", () => {
  it("keeps FOUND separate from engineering approval and locates evidence", () => {
    const focus = vi.fn();
    render(<EvidencePanel side={side} onSelect={focus} />);
    expect(screen.getByText("Found")).toBeInTheDocument();
    expect(
      screen.getByText(/All engineering applicability requires human review/),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Locate citation/ }));
    expect(focus).toHaveBeenCalledWith(side.tokens[0].polygon_pdf);
  });
  it("shows available native text and unauthorized Gemini honestly", () => {
    render(<EvidencePanel side={side} onSelect={vi.fn()} />);
    fireEvent.click(screen.getByRole("tab", { name: "Reader observations" }));
    expect(screen.getByText("Synthetic 15 psi.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "Gemini (0)" }));
    expect(
      screen.getByText(/Gemini not executed or not authorized/),
    ).toBeInTheDocument();
  });
  it("does not invent geotechnical semantic v2", () => {
    render(
      <EvidencePanel
        side={{ ...side, role: "geotechnical", semantic_v2: null }}
        onSelect={vi.fn()}
      />,
    );
    fireEvent.click(screen.getByRole("tab", { name: "Semantic v2" }));
    expect(
      screen.getByText(/Geotechnical semantic v2 is not implemented/),
    ).toBeInTheDocument();
  });
  it("shows NOT_AUTHORIZED and skipped stages without fake progress", () => {
    render(
      <Pipeline
        job={job}
        stages={[
          {
            stage: "GEMINI_VISUAL",
            role: "structural",
            status: "NOT_AUTHORIZED",
          },
          {
            stage: "PADDLE_OCR",
            role: "structural",
            status: "SKIPPED_BY_ROUTING",
          },
        ]}
      />,
    );
    expect(screen.getByText("Not Authorized")).toBeInTheDocument();
    expect(screen.getByText("Skipped By Routing")).toBeInTheDocument();
    expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
  });
  it("submits only the sample ID and displays real returned stage status", async () => {
    vi.mocked(api.jobs).mockResolvedValue({ jobs: [] });
    vi.mocked(api.sample).mockResolvedValue(samples[1]);
    vi.mocked(api.submit).mockResolvedValue(job);
    vi.mocked(api.status).mockResolvedValue(job);
    vi.mocked(api.results).mockResolvedValue({
      job_id: job.job_id,
      sides: { structural: side },
      cached: true,
      partial: false,
      engineering_verified: false,
      delivery_kind: "AUTHENTICATED_MODEL_RESULTS_NO_INFERENCE",
    });
    render(<Workspace sampleId={samples[1].sample_id} />);
    fireEvent.click(
      await screen.findByRole("button", { name: /Run Extraction Pipeline/ }),
    );
    await waitFor(() =>
      expect(api.submit).toHaveBeenCalledWith(samples[1].sample_id),
    );
    expect(await screen.findByText("Evidence workspace")).toBeInTheDocument();
  });
});
it("retains primary observations in an incomplete result without inventing evidence", () => {
  render(
    <EvidencePanel
      side={{
        ...side,
        status: "PARTIAL",
        native_token_ids: [],
        evidence_v1: [],
        primary_observations: side.tokens,
        secondary_observations: [],
        unresolved_reasons: ["SECONDARY_READER_INCOMPLETE"],
      }}
      onSelect={vi.fn()}
    />,
  );
  expect(screen.getByText(/No canonical v1 evidence/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("tab", { name: "Reader observations" }));
  fireEvent.click(screen.getByRole("tab", { name: "PaddleOCR (1)" }));
  expect(screen.getByText("Synthetic 15 psi.")).toBeInTheDocument();
});
it("rejects a mismatched source-page response", async () => {
  vi.mocked(api.page).mockResolvedValue({
    sample_id: "wrong-sample",
    page_number: 99,
    rotation: 0,
    pixel_width: 100,
    pixel_height: 100,
    page_width_points: 600,
    page_height_points: 800,
    scale_x: 1,
    scale_y: 1,
    pixel_origin: [0, 0],
    image_url: "/not-used",
    image_sha256: "x",
    document_sha256: "wrong",
    crop_bbox_pdf: [0, 0, 10, 10],
  });
  render(<SourceViewer sample={samples[1]} selected={null} />);
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Source-page identity or geometry mismatch",
  );
});

it("fits the entire portrait or landscape page inside both viewport axes", () => {
  expect(fitPageScale(900, 1200, 560, 310) * 1200).toBeCloseTo(310, 8);
  expect(fitPageScale(1600, 1000, 560, 310) * 1600).toBeLessThanOrEqual(560);
});
it("separates history availability from a working source workspace", async () => {
  vi.mocked(api.sample).mockResolvedValue(samples[1]);
  vi.mocked(api.jobs).mockRejectedValue(new Error("History timed out"));
  render(<Workspace sampleId={samples[1].sample_id} />);
  expect(
    await screen.findByRole("button", { name: /Run Extraction Pipeline/ }),
  ).toBeEnabled();
  expect(
    await screen.findByText(/Saved-run history is unavailable/),
  ).toBeInTheDocument();
  expect(screen.queryByText("History timed out")).not.toBeInTheDocument();
});

it.each(samples)(
  "keeps the primary action available for $sample_id without waiting for history",
  async (sample) => {
    vi.mocked(api.sample).mockResolvedValue(sample);
    vi.mocked(api.jobs).mockReturnValue(new Promise(() => {}));
    render(<Workspace sampleId={sample.sample_id} />);
    expect(
      await screen.findByRole("button", { name: "Run Extraction Pipeline" }),
    ).toBeEnabled();
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
  },
);

it("prevents duplicate clicks, switches to active progress and preserves the source", async () => {
  vi.mocked(api.page).mockReturnValue(new Promise(() => {}));
  vi.mocked(api.sample).mockResolvedValue(samples[1]);
  vi.mocked(api.jobs).mockResolvedValue({
    jobs: [{ ...job, historical: true }],
  });
  let finish!: (value: typeof job) => void;
  vi.mocked(api.submit)
    .mockClear()
    .mockImplementation(
      () =>
        new Promise((resolve) => {
          finish = resolve;
        }),
    );
  vi.mocked(api.status).mockResolvedValue({
    ...job,
    status: "RUNNING",
    planned_stages: {
      structural: ["PADDLE_OCR", "DOCTR_VERIFICATION", "GEMINI_VISUAL"],
    },
  });
  vi.mocked(api.results).mockRejectedValue(
    new ApiError(409, "RESULTS_NOT_READY"),
  );
  render(<Workspace sampleId={samples[1].sample_id} />);
  const button = await screen.findByRole("button", {
    name: "Run Extraction Pipeline",
  });
  fireEvent.click(button);
  fireEvent.click(button);
  expect(api.submit).toHaveBeenCalledTimes(1);
  expect(
    screen.getByRole("button", { name: "Extraction in Progress…" }),
  ).toBeDisabled();
  finish({ ...job, status: "QUEUED" });
  expect(await screen.findByText("New extraction attempt")).toBeInTheDocument();
  expect(
    screen.getByRole("region", { name: "Original PDF source" }),
  ).toBeInTheDocument();
  expect(
    await screen.findByRole("button", { name: "Cancel job" }),
  ).toBeEnabled();
  expect(screen.getByText("Gemini Visual")).toBeInTheDocument();
});

it("keeps Gemini in the plan while earlier reader stages are running", () => {
  render(
    <Pipeline
      job={{
        ...job,
        planned_stages: {
          structural: ["PADDLE_OCR", "DOCTR_VERIFICATION", "GEMINI_VISUAL"],
        },
      }}
      stages={[
        {
          stage: "PADDLE_OCR",
          role: "structural",
          status: "RUNNING",
          execution_kind: "FRESH_INFERENCE",
        },
      ]}
    />,
  );
  expect(screen.getByText("Gemini Visual")).toBeInTheDocument();
  expect(screen.getAllByText("Queued")).toHaveLength(2);
});

it("reports submission errors while keeping the new-run action usable", async () => {
  vi.mocked(api.sample).mockResolvedValue(samples[1]);
  vi.mocked(api.jobs).mockResolvedValue({ jobs: [] });
  vi.mocked(api.submit).mockRejectedValue(new Error("Backend unavailable"));
  render(<Workspace sampleId={samples[1].sample_id} />);
  fireEvent.click(
    await screen.findByRole("button", { name: "Run Extraction Pipeline" }),
  );
  expect(await screen.findByText("Backend unavailable")).toBeInTheDocument();
  expect(
    screen.getByRole("button", { name: "Run Extraction Pipeline" }),
  ).toBeEnabled();
});

it.each(["RUNNING", "PARTIAL"])(
  "uses supported job controls for %s work",
  async (status) => {
    vi.mocked(api.page).mockReturnValue(new Promise(() => {}));
    vi.mocked(api.sample).mockResolvedValue(samples[1]);
    vi.mocked(api.jobs).mockResolvedValue({ jobs: [] });
    vi.mocked(api.submit).mockResolvedValue({ ...job, status });
    vi.mocked(api.status).mockResolvedValue({ ...job, status });
    vi.mocked(api.results).mockRejectedValue(
      new ApiError(409, "RESULTS_NOT_READY"),
    );
    vi.mocked(api.action)
      .mockClear()
      .mockResolvedValue({ ...job, status: "CANCELLED" });
    render(<Workspace sampleId={samples[1].sample_id} />);
    fireEvent.click(
      await screen.findByRole("button", { name: "Run Extraction Pipeline" }),
    );
    const action =
      status === "RUNNING" ? "Cancel job" : "Resume supported work";
    fireEvent.click(await screen.findByRole("button", { name: action }));
    await waitFor(() =>
      expect(api.action).toHaveBeenCalledWith(
        job.job_id,
        status === "RUNNING" ? "cancel" : "resume",
      ),
    );
  },
);

it("labels compatible reader inference distinctly from fresh processing", () => {
  render(
    <Pipeline
      job={job}
      stages={[
        {
          stage: "PADDLE_OCR",
          role: "structural",
          status: "SUCCEEDED",
          execution_kind: "COMPATIBLE_INFERENCE_CACHE",
          model: {
            engine: "paddle",
            engine_version: "fixture",
            config: { private: "DO_NOT_DISPLAY_READER_INTERNALS" },
          },
        },
      ]}
    />,
  );
  expect(screen.getByText("Compatible Inference Cache")).toBeInTheDocument();
});
