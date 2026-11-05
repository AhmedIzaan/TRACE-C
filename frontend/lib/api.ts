export const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type Level = "blocked" | "warning" | "info";
export type Check = { level: Level; code: string; message: string; pages?: number[] };

export type SubmittedFile = {
  id: string; slot: string; note: string | null; name: string; sha256: string; size: number;
  pages: number | null; status: "checking" | "ok" | "warnings" | "blocked"; checks: Check[];
  info: { disciplines?: Record<string, number>; bookmarks?: number }; uploaded_at: string;
};

export type PagesSummary = {
  files: number; pages: number; ocr_full: number; ocr_words: number; ocr_dropped_lines: number; unread_areas?: number; pages_with_unread?: number;
  blocks: number; pages_with_notes: number; ocr_available: boolean; seconds?: number;
};

export type Job = {
  id: string; kind: "intake" | "extraction"; file_id: string | null; status: "queued" | "running" | "done" | "failed";
  step: string | null; progress: number; error: string | null; created_at: string; finished_at: string | null;
  summary: { pages?: PagesSummary };
};

export type SearchHit = {
  page_id: string; block_id: string | null; file_name: string; slot: string; page: number; width: number; height: number;
  source: "pdf" | "annotation" | "ocr" | "page"; snippet: string; boxes: number[][]; rank: number;
};

export type ProjectForm = {
  name: string; jurisdiction: string; address?: string | null; parcel?: string | null; permit_type?: string | null;
  permit_numbers?: string[]; scope?: string | null; occupancy?: string | null; risk_category?: string | null;
  code_edition?: string | null; engineer_name?: string | null; engineer_license?: string | null;
  submission_type: "initial" | "resubmittal"; cycle: number; new_foundations: boolean; structural_work: boolean;
};

export type Project = ProjectForm & { id: string; warnings_accepted: boolean; created_at: string };

export type Intake = { status: "checking" | "blocked" | "warnings" | "ok"; can_extract: boolean; project_checks: Check[]; files: SubmittedFile[] };

export type ProjectDetail = Project & { files: SubmittedFile[]; jobs: Job[]; intake: Intake };

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const reply = await fetch(`${API}${path}`, init);
  if (!reply.ok) {
    const body = await reply.json().catch(() => ({}));
    throw new Error(typeof body.detail === "string" ? body.detail : `Request failed (${reply.status})`);
  }
  return reply.status === 204 ? (undefined as T) : reply.json();
}

const json = (body: unknown): RequestInit => ({ method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

export const api = {
  slots: () => call<Record<string, string>>("/slots"),
  projects: () => call<Project[]>("/projects"),
  project: (id: string) => call<ProjectDetail>(`/projects/${id}`),
  createProject: (form: ProjectForm) => call<ProjectDetail>("/projects", json(form)),
  updateProject: (id: string, fields: Partial<Project>) =>
    call<ProjectDetail>(`/projects/${id}`, { ...json(fields), method: "PATCH" }),
  upload: (id: string, slot: string, file: File, note?: string) => {
    const body = new FormData();
    body.append("slot", slot);
    body.append("file", file);
    if (note) body.append("note", note);
    return call<SubmittedFile>(`/projects/${id}/files`, { method: "POST", body });
  },
  deleteFile: (fileId: string) => call<void>(`/files/${fileId}`, { method: "DELETE" }),
  extract: (id: string) => call<Job>(`/projects/${id}/extract`, { method: "POST" }),
  search: (id: string, q: string) => call<SearchHit[]>(`/projects/${id}/search?q=${encodeURIComponent(q)}&limit=40`),
  previewUrl: (pageId: string) => `${API}/pages/${pageId}/preview`,
};
