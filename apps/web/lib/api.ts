import type { Dataset, Job, PageOverview, Results, Sample } from "./types";
export const API = (
  process.env.NEXT_PUBLIC_API_ORIGIN || "http://localhost:8000"
).replace(/\/$/, "");
export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}
export async function request<T>(
  path: string,
  init?: RequestInit,
  timeoutMs = 45000,
): Promise<T> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(API + "/api/v1" + path, {
      ...init,
      signal: controller.signal,
      cache: "no-store",
      headers: { "Content-Type": "application/json", ...init?.headers },
    });
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      throw new ApiError(
        response.status,
        typeof data.error === "string" ? data.error : "Backend request failed",
      );
    }
    const data: unknown = await response.json();
    if (!data || typeof data !== "object")
      throw new Error("Invalid backend response");
    return data as T;
  } catch (e) {
    if (e instanceof ApiError) throw e;
    throw new Error("Backend unavailable. Check the localhost API connection.");
  } finally {
    clearTimeout(timer);
  }
}
export async function library() {
  const { datasets } = await request<{ datasets: Dataset[] }>("/datasets");
  if (!Array.isArray(datasets)) throw new Error("Invalid dataset response");
  const groups = await Promise.all(
    datasets.map((d) =>
      request<{ samples: Sample[] }>(
        "/datasets/" + encodeURIComponent(d.dataset_id) + "/samples",
      ),
    ),
  );
  if (groups.some((g) => !Array.isArray(g.samples)))
    throw new Error("Invalid sample response");
  return { datasets, samples: groups.flatMap((g) => g.samples) };
}
let pendingJobs: Promise<{ jobs: Job[] }> | undefined;
function workspaceJobs() {
  if (!pendingJobs) {
    const current = request<{ jobs: Job[] }>(
      "/workspace/jobs",
      undefined,
      90000,
    );
    pendingJobs = current;
    current
      .finally(() => {
        if (pendingJobs === current) pendingJobs = undefined;
      })
      .catch(() => {});
  }
  return pendingJobs;
}
export const api = {
  sample: (id: string) => request<Sample>("/samples/" + encodeURIComponent(id)),
  page: (id: string) =>
    request<PageOverview>(
      "/samples/" + encodeURIComponent(id) + "/source-page",
    ),
  jobs: workspaceJobs,
  submit: (id: string) =>
    request<Job>("/extractions?execution=new_attempt", {
      method: "POST",
      body: JSON.stringify({ sample_id: id }),
    }),
  status: (id: string) =>
    request<Job>("/extractions/" + encodeURIComponent(id)),
  results: (id: string, historical = false) =>
    request<Results>(
      historical
        ? "/workspace/history/" + encodeURIComponent(id) + "/results"
        : "/extractions/" + encodeURIComponent(id) + "/results",
    ),
  action: (id: string, action: "cancel" | "resume") =>
    request<Job>("/extractions/" + encodeURIComponent(id) + "/" + action, {
      method: "POST",
    }),
};
export const imageUrl = (id: string, role: string) =>
  API +
  "/api/v1/samples/" +
  encodeURIComponent(id) +
  "/preview?side=" +
  encodeURIComponent(role);
export const label = (value: string) =>
  value
    .replaceAll("_", " ")
    .toLowerCase()
    .replace(/\b\w/g, (c) => c.toUpperCase());
export const datasetName = (value: string) =>
  value === "oaks"
    ? "Oaks"
    : value === "san_gabriel"
      ? "San Gabriel"
      : label(value);

/** Display titles derive from observed manifest layout/concepts, never extraction answers. */
export function sampleTitle(sample: import("./types").Sample): string {
  const side = Object.values(sample.sides)[0];
  if (!side) return label(sample.topic);
  if (side.context.layout_extent === "FULL_VECTOR_GRID_VISIBLE")
    return "Foundation design table";
  if (side.context.layout_extent === "BOUNDED_VISUAL_REGION")
    return "Visual annotation investigation";
  if (side.concepts.includes("concrete_strength"))
    return "Material strengths & compaction notes";
  if (side.concepts.includes("design_load"))
    return "Foundation bearing & loading notes";
  if (side.concepts.includes("foundation_note")) return "Foundation notes";
  return label(sample.topic);
}
