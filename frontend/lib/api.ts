import type { components } from "./api-types";
import type { Rule } from "./forms";
import { t } from "./i18n";

export const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
/** Pages that work without a login (the staff ones; a county's own `/<county>/login` is checked by `onLoginPage`). */
export const AUTH_PATHS = ["/login", "/reset-password", "/verify-email", "/accept-invite"];
/** The staff workspace's top-level pages and the site's other pages: everything else at the top level is a county's address (`/<county>/...`). */
export const SITE_PREFIXES = ["login", "reset-password", "verify-email", "accept-invite", "mfa", "platform", "projects", "members", "settings", "account", "queue", "reports", "usage", "welcome"];
/** The short name in a portal address (`/demo/apply/x` gives "demo"), or null on a staff or site page. */
export function portalCounty(pathname: string): string | null {
  const first = pathname.split("/")[1] ?? "";
  return first && !SITE_PREFIXES.includes(first) ? first : null;
}
const onLoginPage = (pathname: string) => AUTH_PATHS.includes(pathname) || /^\/[^/]+\/login$/.test(pathname);
/** A county's short name as the server makes them (also checked before a mail's `county=` hint goes into a link). */
export const SLUG = /^[a-z0-9][a-z0-9-]{0,58}[a-z0-9]$/;
/** Where "Log in" leads from a mail's page: the county's own login when the link carried a valid `county` hint, else the staff login. */
export const loginHref = (county: string | null | undefined) => (county && SLUG.test(county) ? `/${county}/login` : "/login");
/** `next` from a query string if it is a path of this site (not `//host`), else `fallback`. */
export const safeNext = (next: string | null | undefined, fallback: string) => (next && next.startsWith("/") && !next.startsWith("//") ? next : fallback);

/** The county the staff workspace works in (chosen in the top bar, from `/me/counties`). Its short name is sent as `X-Jurisdiction`; for a
 * platform root the configuration and settings calls go to `/platform/counties/<id>/...` (a root has no role in a county, T1.4). */
export type ActiveCounty = { slug: string; id: string; root: boolean; name: string };
let active: ActiveCounty | null = null;
export function setActiveCounty(county: ActiveCounty | null) { active = county; }
export const activeCounty = () => active;
/** `path` for the county's own configuration and settings routes; a root's go through the platform router. */
const cfg = (path: string) => (active?.root ? `/platform/counties/${active.id}${path}` : path);
const NO_COUNTY = ["/auth/", "/public/", "/me/counties", "/platform/", "/portal/"];

export type Level = "blocked" | "warning" | "info";
export type Check = { level: Level; code: string; message: string; pages?: number[] };

/** [x0, y0, x1, y1] in PDF points, origin top-left. */
export type Box = number[];

export type SubmittedFile = {
  id: string; slot: string; note: string | null; name: string; sha256: string; size: number;
  pages: number | null; status: "uploading" | "checking" | "ok" | "warnings" | "blocked"; checks: Check[];
  info: { disciplines?: Record<string, number>; bookmarks?: number }; uploaded_at: string;
};

export type StepKey = "pages" | "documents" | "sheets" | "reports" | "facts" | "agents";
export const STEP_KEYS: StepKey[] = ["pages", "documents", "sheets", "reports", "facts", "agents"];

export type Job = {
  id: string; kind: "intake" | "extraction"; file_id: string | null; status: "queued" | "running" | "done" | "failed";
  step: string | null; progress: number; error: string | null; created_at: string; finished_at: string | null;
  steps: StepKey[]; summary: Partial<Record<StepKey, Record<string, number | boolean | string>>>;
};

export type SearchHit = {
  page_id: string; block_id: string | null; file_name: string; slot: string; page: number; width: number; height: number;
  source: "pdf" | "annotation" | "ocr" | "page"; snippet: string; boxes: Box[]; rank: number;
};

export type ProjectForm = {
  name: string; jurisdiction: string; address?: string | null; parcel?: string | null; permit_type?: string | null;
  permit_numbers?: string[]; scope?: string | null; occupancy?: string | null; risk_category?: string | null;
  code_edition?: string | null; engineer_name?: string | null; engineer_license?: string | null;
  submission_type: "initial" | "resubmittal"; cycle: number; new_foundations: boolean; structural_work: boolean;
  /** When staff create the application for someone who has no account yet (T3.8): it becomes theirs when they log in with this email. */
  applicant_name?: string | null; applicant_email?: string | null;
  /** The permit type's form, answered by staff (T3.8); with `permit_type` set to its key. */
  answers?: Record<string, unknown> | null;
  /** How the applicant certified an application staff entered for them (T3.8, D10). */
  certification?: StaffCertification | null;
};
export type StaffCertification = { method: "paper" | "email" | "phone" | "in_person" | "other"; received_on: string; note?: string | null };
/** A permit type's form and documents, for staff entering an application for an applicant (T3.8). */
export type NewApplicationForm = { key: string; name: string; form: import("./forms").FormDef; slots: PublicSlot[] };

export type Project = ProjectForm & {
  /** Submitted or processing and the newest extraction run failed (T4.1): staff can retry it. */
  processing_failed?: boolean;
  id: string; warnings_accepted: boolean; created_at: string; config_version_id?: string | null; answers?: Record<string, unknown> | null;
  /** The county's own number (T2.7), e.g. BLD-2026-00007; null when no permit type was pinned. */
  record_number?: string | null;
  /** Where the application is (backend/app/states.py). */
  state?: ApplicationState;
  /** An expedited application sorts first in the staff queue (T5.5). */
  priority?: "normal" | "expedited";
};
export type Intake = { status: "checking" | "blocked" | "warnings" | "ok"; can_extract: boolean; project_checks: Check[]; files: SubmittedFile[] };
export type ProjectDetail = Project & { files: SubmittedFile[]; jobs: Job[]; intake: Intake };

export type PageRow = {
  id: string; file_id: string; number: number; width: number; height: number; rotation: number; pdf_words: number;
  ocr: string; ocr_words: number; image_cover: number; preview_width: number | null; preview_height: number | null;
  notes: string[]; unread: { box: Box; conf: number }[];
};

export type PageBlock = { id: string; number: number; source: string; text: string; size: number | null };
export type PageDetail = PageRow & { file_name: string; slot: string; blocks: PageBlock[] };

export type DocPart = { kind: string; first_page: number; last_page: number; title?: string | null };
export type DocumentRow = {
  id: string; file_id: string; file_name: string; kind: string; first_page: number; last_page: number;
  title: string | null; firm: string | null; date: string | null; number: string | null;
  parts: DocPart[]; info: Record<string, unknown>; flags: string[];
};

export type Confidence = "high" | "medium" | "low";
export type Seal = { box: Box | null; name: string | null; expiry: string | null; license_number: string | null };
export type SheetSource = { number?: string | null; title?: string | null; page?: number };
export type SheetRead = SheetSource & {
  summary?: string | null; seals?: Seal[];
  title_block?: Record<string, string | boolean | null | undefined>;
};
export type Sheet = {
  id: string; page_id: string; file_name: string; page: number; number: string | null; title: string | null;
  number_box: Box | null; title_box: Box | null; seal: boolean | null; seal_box: Box | null;
  sources: { read?: SheetRead } & Record<string, SheetSource | SheetRead | Record<string, unknown> | undefined>;
  confidence: Confidence; flags: string[];
  /** What a reviewer corrected (T6.6); `number` and `title` above are already the corrected ones. */
  corrected?: Record<string, { old: unknown; new: unknown; by?: string; at?: string; id?: string; reason?: string | null }>;
};

/** One place a finding points at. Findings about a missing document point at the application form: no document, page or box. */
export type Evidence = {
  document_id: string | null; page_id: string | null; box: Box | null; quote: string;
  source: "pdf" | "ocr" | "image" | "form" | "markup"; role: string;
};
/** What an agent put in `info`. Which keys exist depends on the agent; the ones below are the display texts. */
export type FindingInfo = { status?: string; label?: string; sub?: string; hint?: string; note?: string; where?: string; count?: number } & Record<string, unknown>;
/** A stored finding, as `GET /projects/{id}/findings` returns it. The OpenAPI schema leaves `evidence` and `info` open. */
/** A person's decision on a finding (T6.2): the newest one; the history is GET /findings/{id}/decisions. */
export type FindingDecision = { id: string; decision: "confirmed" | "edited" | "dismissed" | "reopened"; reason: string | null; edited_sentence: string | null; sentence: string; by: string; by_name: string | null; at: string };
export type FindingRow = Omit<components["schemas"]["FindingOut"], "evidence" | "info" | "decision"> & { evidence: Evidence[]; info: FindingInfo; decision?: FindingDecision | null; agent_label?: string | null };

/** How a drawn reference came out. The backend sets this; the labels live in lib/refs.ts. */
export type RefStatus =
  | "view" | "sheet" | "not_in_set" | "number_typo" | "detail_missing" | "unclear" | "discipline" | "discipline_missing";
export type LinkInfo = {
  status?: RefStatus; drawn_as?: string; read_text?: string; read_box?: Box; in_index?: boolean; same_sheet?: boolean;
  detail_unchecked?: boolean; our_text?: string | null; source?: "pdf" | "ocr" | "image"; grounded?: boolean;
  sheets?: number[]; discipline?: string; detail_found?: boolean;
} & Record<string, unknown>;
export type LinkRow = {
  id: string; kind: "reference" | "cites"; file_name: string; page: number; page_id: string; box: Box | null;
  text: string; target: string | null; detail: string | null; parsed: Record<string, unknown>;
  to_page: number | null; to_file: string | null; to_document_id: string | null; resolved: boolean; info: LinkInfo;
};

export type Statement = {
  id: string; kind: string; file_name: string; page: number; page_id: string; heading: string | null;
  number: string | null; text: string; box: Box | null;
  info: { inferred?: boolean; labels_by?: string; grounded?: boolean; source?: "pdf" | "ocr" | "image" } & Record<string, unknown>;
};

export type RegionKind = "view" | "table" | "notes" | "seal" | "title_block" | "revision_block" | "legend" | "key_plan" | "image" | "other";
export type TableInfo = { title?: string | null; header: string[]; rows: string[][]; footnotes: string[]; cells_grounded: number; cells: number };
export type Region = {
  id: string; kind: RegionKind; file_name: string; page: number; page_id: string; label: string | null; box: Box;
  info: { scale?: string | null; title?: string | null; description?: string | null; notes_read?: number; table?: TableInfo } & Record<string, unknown>;
};

export type Fact = {
  id: string; file_name: string; document_id: string; page: number; page_id: string; topic: string;
  value_text: string; value_num: number | null; unit: string | null; condition: string | null; quote: string; box: Box | null;
  source: "note" | "table" | "page"; ok: boolean;
  corrected?: Record<string, { old: unknown; new: unknown; by?: string; at?: string; id?: string; reason?: string | null }>;
  info: { checks?: Record<string, string>; printed?: { value?: string | null; unit?: string | null; per?: string | null } } & Record<string, unknown>;
};

export type CompareStatus = "match" | "matches_latest" | "matches_older" | "differs" | "drawing_only" | "report_only";
export type CompareReport = { document: string; date: string | null; facts: Fact[]; same: boolean };
export type CompareRow = { topic: string; status: CompareStatus; drawing: Fact[]; reports: CompareReport[] };

export type Section = {
  id: string; parent_id: string | null; order: number; level: number; number: string | null; title: string;
  page: number; page_id: string; last_page: number; box: Box | null; source: string;
};

/** A failed request. `errors` is set for a refused configuration (422): every problem with its path in the content. */
export class ApiError extends Error {
  status = 0;
  errors?: { path: string; message: string }[];
}

/** Every request carries the session cookie and names the county. A 401 (not logged in, or the session ended) goes to /login. */
async function call<T>(path: string, init?: RequestInit, opts: { auth?: boolean } = {}): Promise<T> {
  const reply = await fetch(`${API}${path}`, {
    ...init, credentials: "include",
    headers: { ...(active && !NO_COUNTY.some((p) => path.startsWith(p)) ? { "X-Jurisdiction": active.slug } : {}), ...init?.headers },
  });
  if (!reply.ok) {
    if (reply.status === 401 && !opts.auth && typeof window !== "undefined" && !onLoginPage(window.location.pathname)) {
      const here = window.location.pathname;
      const county = portalCounty(here);
      // Someone with no login who types the bare address gets the front door, not a sign-in form; staff sign in from there.
      if (here === "/") window.location.assign("/welcome");
      else window.location.assign(`${county ? `/${county}/login` : "/login"}?next=${encodeURIComponent(here + window.location.search)}`);
    }
    const body = await reply.json().catch(() => ({}));
    // A platform root that has not passed the second factor in this session (T1.8): to the code page, which comes back here.
    if (reply.status === 403 && (body.detail === "mfa_required" || body.detail === "mfa_setup_required") && typeof window !== "undefined"
        && !onLoginPage(window.location.pathname) && window.location.pathname !== "/mfa") {
      window.location.assign(`/mfa?next=${encodeURIComponent(window.location.pathname + window.location.search)}`);
    }
    const detail = body.detail;
    const failure = new ApiError(typeof detail === "string" ? detail : typeof detail?.message === "string" ? detail.message : `Request failed (${reply.status})`);
    failure.status = reply.status;
    if (Array.isArray(detail?.errors)) failure.errors = detail.errors;
    throw failure;
  }
  return reply.status === 204 ? (undefined as T) : reply.json();
}

/** The /auth calls: a 401 here is an answer (wrong password), not a reason to leave the page. */
const authCall = <T,>(path: string, init?: RequestInit) => call<T>(path, init, { auth: true });
/** `mfa`: "none" (not a platform root), "ok" (second factor passed in this session), "required" (enter a code) or "setup_required" (enrol first). */
/** A sample file of the demo (T10.8): the only files a demo account may upload; download at `${API}/demo/samples/<file>`. */
export type DemoSample = { file: string; title: string; slot: string; project: string; pages: number; size: number };
export type Me = { id: string; email: string; name: string; email_verified: boolean; is_platform_root: boolean; mfa: "none" | "ok" | "required" | "setup_required"; demo: boolean };
export type MfaSetup = { secret: string; otpauth_uri: string; issuer: string; account: string };

export type StaffRole = "county_admin" | "review_lead" | "reviewer" | "outside_reviewer";
export const ROLE_LABELS: Record<StaffRole, string> = {
  county_admin: "County admin", review_lead: "Review lead", reviewer: "Reviewer", outside_reviewer: "Outside reviewer",
};
/** What an outside reviewer was given: application (project) ids and the disciplines of findings. */
export type Limits = { applications?: string[]; disciplines?: string[] };
export type Member = {
  id: string; user_id: string; name: string; email: string; role: StaffRole; limits: Limits;
  expires_at: string | null; created_at: string; expired: boolean;
};
export type Invitation = {
  id: string; email: string; role: StaffRole; limits: Limits; expires_at: string | null; created_at: string;
  valid_until: string; expired: boolean; invited_by: string | null;
};
export type MemberList = { members: Member[]; invitations: Invitation[] };
export type MemberInput = { role: StaffRole; limits?: Limits; expires_at?: string | null };
/** The caller's role in the county and what it may do (GET /me/access). */
export type Access = { county: { slug: string; name: string }; role: StaffRole | "applicant" | "platform"; limits: Limits; actions: string[]; branding: PublicBranding };
/** What every role of the county sees of its branding (T2.7). `logo` is the image's sha256 (a cache key), null when there is none. */
export type PublicBranding = {
  display_name: string | null; primary_color: string | null; logo: string | null; contact_email: string | null; contact_phone: string | null; address: string | null;
};
/** One entry of GET /me/counties: where the caller has a role. `platform` is a root (every county; `grant_*`: a support grant that opens applications). */
export type MyCounty = {
  id: string; slug: string; name: string; role: StaffRole | "applicant" | "platform"; grant_active: boolean; grant_until: string | null;
};
/** The public pages' data (GET /public/counties/..., no login; backend/app/portal.py). */
export type PublicCounty = { slug: string; name: string; state: string | null; branding: PublicBranding };
export type PublicSlot = {
  key: string; label: string; kind: SlotKind; help: string; requirement: "required" | "conditional" | "optional"; reason: string | null;
};
export type PublicPermitType = { key: string; name: string; description: string; sections: string[]; slots: PublicSlot[] };
export type InvitePreview = { email: string; role: StaffRole; county: string; has_account: boolean };
export type InviteAccepted = { ok: true; county: string; county_name: string; role: StaffRole; new_account: boolean };

/** One county on the platform root's page: counts only (never content). `my_grant_until` is until when this root may open it. */
export type CountyUsage = {
  id: string; slug: string; name: string; state: string | null; created_at: string; last_activity: string | null; my_grant_until: string | null;
  members: number; admins: number; projects: number; versions: number; files: number; pages: number; findings: number;
  llm_calls: number; llm_tokens_in: number; llm_tokens_out: number; active_grants: number;
};
/** A support grant a county gave to platform staff (GET /support/grants). */
export type SupportGrant = {
  id: string; grantee_name: string; grantee_email: string; granted_by: string | null; reason: string; starts_at: string; ends_at: string;
  revoked_at: string | null; created_at: string; status: "active" | "expired" | "revoked"; uses: number; last_used_at: string | null;
};
export type GrantInput = { grantee_email: string; hours: number; reason: string };
export const MAX_GRANT_HOURS = 72;

/** The content of one configuration version (T2.1; config/schemas/permit_type.schema.json). */
export type SlotKind = "drawings" | "report" | "other";
export type ConfigSlot = {
  key: string; label: string; kind: SlotKind; multiple: boolean; required_if: boolean | Record<string, unknown>;
  help?: string; if_missing?: "blocked" | "warning";
};
/** A slot of one application (GET /projects/{id}/slots): `required` for its answers now, `reason` says why (T2.3). */
export type ProjectSlot = {
  key: string; label: string; kind: SlotKind; multiple: boolean; help: string; if_missing: "blocked" | "warning";
  required: boolean; reason: string | null; condition: string | null; fields: { name: string; label: string; answer: unknown; shown: string }[];
};
/** A starter workflow a county can choose for a permit type (T5.3), and the county's choices (`settings.workflow`). */
export type WorkflowTemplate = { key: string; name: string; description: string; steps: { id: string; type: "agent" | "human"; agent: string | null; queue: string | null; title: string }[] };
export type NotifyTarget = "applicant" | "leads" | "queue";
export type WorkflowNode = { id: string; title: string } & (
  { type: "agent"; agent: string }
  | { type: "human"; queue: string }
  | { type: "condition"; rule: Rule }
  | { type: "custom"; instruction: string; reads: string[] }
  | { type: "notify"; target: NotifyTarget; queue: string; subject: string; message: string }
);
export type WorkflowEdge = { from: string; to: string };
export type WorkflowGraph = { key: string; name: string; description: string; nodes: WorkflowNode[]; edges: WorkflowEdge[] };
export type WorkflowChoice = { template?: string; agents?: Record<string, boolean>; queues?: Record<string, string>; graph?: WorkflowGraph };
/** A test run of the builder's working copy on an application (T11.5): each step's outcome, nothing written to the application. */
export type WorkflowTestStatus = "done" | "skipped" | "failed" | "blocked" | "would_wait" | "would_send";
export type WorkflowTestFinding = { fingerprint: string; severity: string; kind: string; sentence: string; quote: string | null; page_id: string | null };
export type WorkflowTestStep = {
  node_id: string; kind: WorkflowNode["type"]; title: string; status: WorkflowTestStatus; error: string | null; after: string[];
  result: {
    outcome?: "matched" | "not_matched" | "unavailable"; missing_fields?: string[]; condition_id?: string; blocked_by?: string; queue?: string | null;
    findings?: number; live?: number; new?: number; gone?: number; same?: number; items?: WorkflowTestFinding[];
    target?: NotifyTarget; count?: number; emails?: { to: string; name: string; subject: string }[];
  };
};
export type WorkflowTestRun = {
  id: string; project_id: string; version_id: string; project_name: string | null; status: "running" | "done" | "failed"; error: string | null;
  created_at: string; finished_at: string | null; graph: WorkflowGraph;
  summary: { steps: Partial<Record<WorkflowTestStatus, number>>; findings: number; new: number; gone: number; emails: number } | null;
  steps?: WorkflowTestStep[];
};
export type WorkflowTestSample = { id: string; name: string; record_number: string | null; permit_type: string | null; state: string; version: number };
export type WorkflowTestEstimate = { custom_checks: number; model_calls_max: number; model_access: boolean; budget: { blocked: boolean; limit: number; used: number; remaining: number | null } };
export type WorkflowPreview = { graph: WorkflowGraph; catalog: { id: string; title: string; discipline: string; version: string }[]; queues: string[]; editable: boolean };
export type ConfigContent = { form: { schema: Record<string, unknown>; ui: Record<string, unknown> }; slots: ConfigSlot[]; settings: Record<string, unknown> };
export type ConfigVersionSummary = {
  id: string; number: number; state: "draft" | "published"; content_sha256: string; created_at: string; updated_at: string;
  published_at: string | null; used_at: string | null; created_by: string | null; published_by: string | null;
};
export type ConfigVersion = ConfigVersionSummary & { content: ConfigContent };
export type PermitTypeRow = {
  id: string; key: string; name: string; active: boolean;
  current: { number: number; published_at: string } | null; draft: { number: number; updated_at: string } | null;
};
export type PermitTypeDetail = {
  id: string; key: string; name: string; active: boolean; created_at: string;
  current: ConfigVersion | null; draft: ConfigVersion | null; versions: ConfigVersionSummary[];
};
export type ConfigTemplate = { key: string; name: string; description: string; slots: number };
export type ConfigProblem = { path: string; message: string };
/** The server's verdict on a set of answers (POST /permit-types/{key}/validate-answers); `source` is null when the form was sent along. */
export type AnswersCheck = { ok: boolean; errors: ConfigProblem[]; source: { state: "draft" | "published"; number: number } | null };

/** The county's settings (T2.7; config/schemas/jurisdiction_settings.schema.json). Every part is optional. */
export type SettingsLogo = { sha256: string; content_type: "image/png" | "image/jpeg"; size: number; width?: number; height?: number; name?: string };
export type AdoptedCode = { code: string; edition: string; effective_from: string; effective_to?: string | null; amendments_note?: string; amendments_url?: string | null };
export type DueRound = { days: number; calendar: "business" | "calendar" };
export type DueRounds = { first_review?: DueRound; resubmittal?: DueRound };
export type SettingsContent = {
  branding?: { display_name?: string; primary_color?: string; contact_email?: string; contact_phone?: string; address?: string; logo?: SettingsLogo | null };
  codes?: AdoptedCode[];
  numbering?: { format?: string; types?: Record<string, { prefix?: string; format?: string }> };
  due_days?: { default?: DueRounds; types?: Record<string, DueRounds>; holidays?: { date: string; name?: string }[] };
  emails?: Record<string, { subject?: string; intro?: string }>;
  data_use?: { improve_checks?: boolean; agreed_by?: string; agreed_on?: string };
  /** Which staff emails the county wants (T5.4); each is on unless false. */
  notifications?: { task_assigned?: boolean; task_due_soon?: boolean; task_overdue?: boolean; overdue_digest?: boolean };
};
/** What would be copied to improve our checks, and whether the county allowed it (B6). */
export type DataUsePreview = { enabled: boolean; decisions: number; by_decision: Record<string, number>;
  examples: { agent: string; kind: string | null; severity: string | null; discipline: string | null; decision: string; sentence: string; reason: string | null; edited_sentence: string | null }[] };
export type SettingsVersion = { number: number; created_at: string; created_by: string | null; actor_kind: "user" | "platform"; changed: string[]; content_sha256: string };
export type SettingsMeta = {
  permit_types: { key: string; name: string }[];
  editions: { code: string; label: string; editions: { edition: string; seeded: boolean }[] }[];
  email_templates: { name: string; placeholders: string[]; default_subject: string }[];
  number_tokens: string[]; default_format: string; min_contrast: number; logo: { types: string[]; max_bytes: number };
};
export type SettingsState = { version: SettingsVersion | null; content: SettingsContent; warnings: ConfigProblem[]; meta: SettingsMeta };
export type AdoptedOn = {
  date: string; version: number | null;
  codes: { code: string; edition: string; effective_from: string; effective_to: string | null; amendments_note: string; amendments_url: string | null; seeded: boolean }[];
};
/** An applicant's application on the portal (T3.3; backend/app/applications.py). States: backend/app/states.py (T3.6). */
export type ApplicationState = "draft" | "submitted" | "processing" | "intake" | "in_review" | "corrections_sent" | "resubmitted"
  | "approved" | "returned" | "withdrawn" | "expired";
/** Each state in the applicant's words. */
export const STATE_WORD: Record<ApplicationState, string> = {
  draft: t("state.draft"), submitted: t("state.submitted"), processing: t("state.processing"), intake: t("state.intake"), in_review: t("state.in_review"),
  corrections_sent: t("state.corrections_sent"), resubmitted: t("state.resubmitted"), approved: t("state.approved"), returned: t("state.returned"),
  withdrawn: t("state.withdrawn"), expired: t("state.expired"),
};
/** Each state in the staff's words. */
export const STAFF_STATE: Record<ApplicationState, string> = {
  draft: "Draft", submitted: "Submitted", processing: "Processing", intake: "At intake", in_review: "In review",
  corrections_sent: "Corrections sent", resubmitted: "Resubmitted", approved: "Approved", returned: "Returned to applicant",
  withdrawn: "Withdrawn", expired: "Expired",
};
export type ApplicationSummary = {
  id: string; state: ApplicationState; name: string; permit_type: string | null; county: { slug: string; name: string };
  record_number: string | null; created_at: string; updated_at: string | null;
  /** Whose move it is (T3.7): you, the county, or nobody (closed). */
  turn: "applicant" | "county" | "none";
};
export type AppVersion = { number: number; status: "open" | "frozen"; created_at: string; frozen_at: string | null; files: SubmittedFile[] };
export type AppEvent = {
  id: string; event: string; at: string; by: "you" | "county";
  detail: { to?: ApplicationState; from?: ApplicationState; record_number?: string; version?: number; name?: string; slot?: string };
};
/** One snapshot from the progress stream (T4.1): the applicant's line, and the staff's list of jobs. */
export type ApplicantProgress = { state: ApplicationState | null; progress: number | null; failed: boolean; done: boolean };
export type StaffProgress = { state: string | null; busy: boolean; done: boolean; jobs: { id: string; kind: string; status: string; step: string | null; progress: number; error: string | null }[] };
/** A workflow run on an application (T5.1; backend/app/workflow.py). */
export type StepState = "pending" | "queued" | "running" | "waiting" | "done" | "failed" | "skipped";
export type WorkflowStep = {
  id: string; node_id: string; kind: "agent" | "human" | "condition" | "notify"; agent: string | null; title: string; queue: string | null; status: StepState; attempts: number;
  error: string | null;
  result: { findings?: number; outcome?: "matched" | "not_matched" | "unavailable"; condition_id?: string; target?: NotifyTarget; queue?: string; queued?: number; reason?: string };
  after: string[]; started_at: string | null; finished_at: string | null;
  assignee_user_id: string | null; assignee_name: string | null; due_on: string | null; overdue: boolean;
};
/** A comment (for the applicant, sent with its round) or an internal note (staff only) on an application (T6.3). */
export type CommentRow = {
  id: string; kind: "comment" | "note"; body: string; round: number; finding_agent: string | null; finding_fingerprint: string | null;
  code_ref: { code?: string; edition?: string; section?: string } | null; evidence: Evidence[]; author_id: string; author_name: string | null;
  row_version: number; released_at: string | null; created_at: string; updated_at: string;
  /** T7.4: copied from the previous round; the checks no longer find its finding; a reviewer closed it; the applicant's answer to it (T7.2). */
  carried_from?: string | null; may_be_resolved?: boolean; resolved_at?: string | null; answer?: { body: string; at: string } | null;
};
export type CommentRevision = { row_version: number; body: string; edited_by: string; edited_by_name: string | null; at: string };
/** AI usage for a county (T10.1). */
/** AI usage of every county, for the platform root (T10.1). */
export type PlatformUsage = {
  days: number; month: string;
  total: { api_calls: number; cache_hits: number; failed: number; tokens_in: number; tokens_out: number };
  counties: { id: string | null; slug: string; name: string; api_calls: number; cache_hits: number; failed: number; tokens_in: number; tokens_out: number; month_calls: number; limit: number; day_limit: number; source: "platform" | "file" | "default"; share: number | null; reached: boolean }[];
  by_day: { day: string; api_calls: number; cache_hits: number; failed: number; tokens_in: number; tokens_out: number }[];
  by_step: { step: string; api_calls: number; cache_hits: number; failed: number; tokens_in: number; tokens_out: number }[];
};
/** The county's monthly AI budget (G3): model calls sent to the provider, cache answers not counted. limit 0 = no limit. */
export type AiBudget = { month: string; limit: number; used: number; remaining: number | null; share: number | null; warn: boolean; reached: boolean;
  day: string; day_limit: number; day_used: number; day_reached: boolean; blocked: boolean; source: "platform" | "file" | "default" };
export type ProjectBudget = { pages: number; calls: number; budget: AiBudget; would_exceed: boolean };
export type UsageSummary = {
  days: number;
  budget: AiBudget;
  total: { calls: number; api_calls: number; cache_hits: number; failed: number; tokens_in: number; tokens_out: number; seconds: number; cache_share: number | null; cost_usd: number | null };
  by_day: { day: string; calls: number; api_calls: number; tokens_in: number; tokens_out: number }[];
  by_step: { step: string; calls: number; api_calls: number; tokens_in: number; tokens_out: number }[];
  by_model: { model: string; calls: number; api_calls: number; tokens_in: number; tokens_out: number }[];
};
/** Supervisor numbers (T10.2). */
export type ReportSummary = {
  days: number;
  backlog: { by_state: Record<string, number>; closed: Record<string, number>; open_total: number; tasks_waiting: number; tasks_overdue: number };
  rounds: { released: number; average_days: number | null; median_days: number | null; submission_to_intake_decision_days: { count: number; average: number | null; median: number | null } };
  rounds_per_application: { approved: number; average_rounds: number | null; distribution: Record<string, number> };
  findings: { by_agent: Record<string, { confirmed: number; edited: number; dismissed: number; decided: number; dismissed_share: number | null }>; decided: number; dismissed: number; agent_labels?: Record<string, string> };
};
/** A county's standard comment (T6.7). */
export type CommentTemplate = { id: string; title: string; body: string; code: string | null; section: string | null; archived: boolean; created_at: string; updated_at: string };
/** The approval of an application and its stamped files (T7.5). */
export type ApprovalInfo = { approved_at: string; approved_by_name?: string | null; stamp: { lines: string[]; date: string }; version_id: string; files: { n: number; name: string; pages: number; size: number }[] };
/** What changed between two versions (T7.3). */
export type VersionRow = { id: string; number: number; status: "open" | "frozen"; created_at: string; frozen_at: string | null; files: number };
export type ChangeStatus = "unchanged" | "changed" | "added" | "removed";
export type VersionDiff = {
  from: number; to: number; sheets_ready: boolean;
  files: { slot: string; name: string; status: ChangeStatus; pages_from: number | null; pages_to: number | null }[];
  sheets: { key: string; status: ChangeStatus; title: string | null; page_id_from?: string; page_id_to?: string; moved?: string[]; words_added?: number; words_removed?: number }[];
  summary: { files: Record<ChangeStatus, number>; sheets: Record<ChangeStatus, number> };
};
/** What releasing the round would do (T6.5), and what the applicant reads once it is released. */
export type RoundInfo = { round: number; ready: number; open_steps: string[]; released: boolean; can_release: boolean };
export type AppComment = { id: string; answer: string | null; round: number; body: string; where: string | null; quote: string | null; code: string | null; sent_at: string };
/** A task waiting for a person (T5.5): GET /tasks. */
export type TaskRow = {
  id: string; title: string; queue: string | null; since: string | null; due_on: string | null; overdue: boolean; mine: boolean; can_claim: boolean;
  project: { id: string; name: string; record_number: string | null; address: string | null; priority: "normal" | "expedited" };
  assignee: { id: string; name: string | null } | null;
};
export type QueueRow = { queue: string; open: boolean; open_tasks: number; members: { user_id: string; name: string; email: string; role: string }[] };
export type WorkflowRun = { id: string; template: string; name: string | null; status: "running" | "done" | "failed" | "cancelled"; created_at: string; finished_at: string | null; steps: WorkflowStep[] };
export type Application = Omit<ApplicationSummary, "permit_type"> & {
  permit_type: { key: string; name: string } | null; config_version: number | null; draft_step: number | null;
  form: import("./forms").FormDef; answers: import("./forms").Answers; errors: import("./forms").FormError[]; slots: ProjectSlot[]; files: SubmittedFile[];
  /** What the applicant certifies on submit (D10), and when it was submitted. */
  statement: string; submitted_at: string | null; versions: AppVersion[];
  /** What the county wrote when it returned the application at intake (T4.2); null otherwise. */
  return_message: string | null;
};
export type UploadTicket = { file: SubmittedFile; url: string; headers: Record<string, string>; expires_in: number };
export type NumberPreview = { number: string; format: string; prefix: string; next: number; permit_type: string | null };

const json = (body: unknown): RequestInit => ({ method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

export const api = {
  me: () => call<Me>("/auth/me"),
  login: (email: string, password: string) => authCall<Me>("/auth/login", json({ email, password })),
  logout: () => authCall<void>("/auth/logout", { method: "POST" }),
  /** One-click demo logins (T10.8): the accounts offered (none when off) and the county the applicant opens, and the login itself. */
  demoAccounts: () => authCall<{ county: string; accounts: { key: string; name: string }[] }>("/auth/demo"),
  demoSamples: () => authCall<{ samples: DemoSample[] }>("/demo/samples"),
  demoLogin: (account: string) => authCall<Me>("/auth/demo", json({ account })),
  updateMe: (name: string) => authCall<{ ok: true; name: string }>("/auth/me", { ...json({ name }), method: "PUT" }),
  changePassword: (current_password: string, new_password: string) => authCall<{ ok: true }>("/auth/password/change", json({ current_password, new_password })),
  mfaSetup: () => authCall<MfaSetup>("/auth/mfa/setup", { method: "POST" }),
  mfaConfirm: (code: string) => authCall<{ ok: true; recovery_codes: string[] }>("/auth/mfa/confirm", json({ code })),
  mfaVerify: (input: { code: string } | { recovery_code: string }) => authCall<{ ok: true; recovery_codes_left?: number }>("/auth/mfa/verify", json(input)),
  forgotPassword: (email: string, county?: string) => authCall<{ ok: true }>("/auth/password/forgot", json({ email, county })),
  signup: (email: string, name: string, password: string, county?: string) => authCall<{ ok: true }>("/auth/signup", json({ email, name, password, county })),
  myCounties: () => call<MyCounty[]>("/me/counties"),
  publicCounty: (slug: string) => call<PublicCounty>(`/public/counties/${slug}`),
  publicPermitTypes: (slug: string) => call<PublicPermitType[]>(`/public/counties/${slug}/permit-types`),
  publicPermitType: (slug: string, key: string) => call<PublicPermitType>(`/public/counties/${slug}/permit-types/${key}`),
  myApplications: () => call<ApplicationSummary[]>("/portal/applications"),
  startApplication: (slug: string, permitType: string) => call<Application>(`/portal/${slug}/applications`, json({ permit_type: permitType })),
  applicationHistory: (slug: string, id: string) => call<AppEvent[]>(`/portal/${slug}/applications/${id}/activity`),
  application: (slug: string, id: string) => call<Application>(`/portal/${slug}/applications/${id}`),
  /** Autosave: `answers` merges into the saved ones (null removes a field); saved even with errors, which come back. */
  saveApplication: (slug: string, id: string, body: { answers?: Record<string, unknown>; step?: number }) =>
    call<Application>(`/portal/${slug}/applications/${id}`, { ...json(body), method: "PATCH" }),
  /** A direct upload (T3.4): a signed URL to PUT the file to storage, then `completeUpload`. Portal pages name the county themselves. */
  startUpload: (slug: string, projectId: string, body: { slot: string; name: string; size: number }) =>
    call<UploadTicket>(`/projects/${projectId}/uploads`, { ...json(body), headers: { "Content-Type": "application/json", "X-Jurisdiction": slug } }),
  completeUpload: (slug: string, fileId: string) => call<SubmittedFile>(`/files/${fileId}/complete`, { method: "POST", headers: { "X-Jurisdiction": slug } }),
  removeFile: (slug: string, fileId: string) => call<void>(`/files/${fileId}`, { method: "DELETE", headers: { "X-Jurisdiction": slug } }),
  submitApplication: (slug: string, id: string, body: { certify: boolean; name: string }) =>
    call<Application>(`/portal/${slug}/applications/${id}/submit`, json(body)),
  withdrawApplication: (slug: string, id: string, reason: string) => call<{ state: string }>(`/portal/${slug}/applications/${id}/withdraw`, json({ reason })),
  deleteApplication: (slug: string, id: string) => call<void>(`/portal/${slug}/applications/${id}`, { method: "DELETE" }),
  /** A county's logo on its public pages (no login needed). `sha` busts the cache when the logo changes. */
  /** Server-sent-event streams (T4.1). A stream cannot send the county header, so it goes in the query. */
  progressUrl: (projectId: string) => `${API}/projects/${projectId}/progress?jurisdiction=${active?.slug ?? ""}`,
  applicantProgressUrl: (slug: string, id: string) => `${API}/portal/${slug}/applications/${id}/progress`,
  publicLogoUrl: (slug: string, sha: string) => `${API}/public/counties/${slug}/logo?v=${sha.slice(0, 12)}`,
  resetPassword: (token: string, password: string) => authCall<{ ok: true }>("/auth/password/reset", json({ token, password })),
  verifyEmail: (token: string) => authCall<{ ok: true }>("/auth/verify", json({ token })),
  /** Who is logged in, or null: for pages that work without a login (no redirect on 401). */
  meOrNull: () => authCall<Me>("/auth/me").catch(() => null),
  invitePreview: (token: string) => authCall<InvitePreview>("/auth/invite/preview", json({ token })),
  inviteAccept: (token: string, name?: string, password?: string) => authCall<InviteAccepted>("/auth/invite/accept", json({ token, name, password })),
  /** The caller's role and actions in the active county. A platform root has no role there, but may use configuration and settings at any time. */
  access: async (): Promise<Access> => {
    if (active?.root) {
      return { county: { slug: active.slug, name: active.name }, role: "platform", limits: {}, branding: { display_name: null, primary_color: null, logo: null, contact_email: null, contact_phone: null, address: null },
        actions: ["access.read", "code.read", "config.read", "config.manage", "settings.read", "settings.manage"] };
    }
    return call<Access>("/me/access");
  },
  members: () => call<MemberList>("/members"),
  inviteMember: (email: string, input: MemberInput) => call<Invitation>("/members/invitations", json({ email, ...input })),
  resendInvite: (id: string) => call<Invitation>(`/members/invitations/${id}/resend`, { method: "POST" }),
  revokeInvite: (id: string) => call<void>(`/members/invitations/${id}`, { method: "DELETE" }),
  changeMember: (id: string, input: MemberInput) => call<Member>(`/members/${id}`, { ...json(input), method: "PATCH" }),
  endMember: (id: string) => call<{ ok: true }>(`/members/${id}/end`, { method: "POST" }),
  supportGrants: () => call<SupportGrant[]>("/support/grants"),
  createGrant: (input: GrantInput) => call<SupportGrant>("/support/grants", json(input)),
  revokeGrant: (id: string) => call<SupportGrant>(`/support/grants/${id}/revoke`, { method: "POST" }),
  setCountyBudget: (id: string, calls_per_month: number | null, calls_per_day: number | null) => call<{ slug: string; monthly: number; daily: number; source: string }>(`/platform/counties/${id}/budget`, { ...json({ calls_per_month, calls_per_day }), method: "PUT" }),
  platformUsage: (days = 30) => call<PlatformUsage>(`/platform/usage?days=${days}`),
  platformCounties: () => call<CountyUsage[]>("/platform/counties"),
  createCounty: (slug: string, name: string, state: string) => call<{ id: string; slug: string; name: string }>("/platform/counties", json({ slug, name, state: state || null })),
  inviteFirstAdmin: (countyId: string, email: string) => call<Invitation>(`/platform/counties/${countyId}/admins`, json({ email })),
  configTemplates: () => call<ConfigTemplate[]>(cfg("/config-templates")),
  permitTypes: () => call<PermitTypeRow[]>(cfg("/permit-types")),
  permitType: (key: string) => call<PermitTypeDetail>(cfg(`/permit-types/${key}`)),
  createPermitType: (input: { template?: string; key?: string; name?: string }) => call<PermitTypeDetail>(cfg("/permit-types"), json(input)),
  importPermitType: (yaml: string) => call<PermitTypeDetail>(cfg("/permit-types/import"), { method: "POST", headers: { "Content-Type": "text/yaml" }, body: yaml }),
  updatePermitType: (key: string, input: { name?: string; active?: boolean }) => call<PermitTypeDetail>(cfg(`/permit-types/${key}`), { ...json(input), method: "PATCH" }),
  saveDraft: (key: string, content: ConfigContent, expected?: string) => call<PermitTypeDetail>(cfg(`/permit-types/${key}/draft`), { ...json({ content, expected }), method: "PUT" }),
  discardDraft: (key: string, expected: string) => call<void>(cfg(`/permit-types/${key}/draft?expected=${encodeURIComponent(expected)}`), { method: "DELETE" }),
  publish: (key: string, expected: string) => call<PermitTypeDetail>(cfg(`/permit-types/${key}/publish?expected=${encodeURIComponent(expected)}`), { method: "POST" }),
  workflowPreview: (key: string, workflow: WorkflowChoice) => call<WorkflowPreview>(cfg(`/permit-types/${key}/workflow-preview`), json({ workflow })),
  workflowTestSamples: (key: string) => call<WorkflowTestSample[]>(`/permit-types/${key}/workflow-tests/samples`),
  workflowTestEstimate: (key: string, workflow: WorkflowChoice, project_id: string) => call<WorkflowTestEstimate>(`/permit-types/${key}/workflow-tests/estimate`, json({ workflow, project_id })),
  startWorkflowTest: (key: string, workflow: WorkflowChoice, project_id: string) => call<WorkflowTestRun>(`/permit-types/${key}/workflow-tests`, json({ workflow, project_id })),
  workflowTests: (key: string) => call<WorkflowTestRun[]>(`/permit-types/${key}/workflow-tests`),
  workflowTest: (key: string, id: string) => call<WorkflowTestRun>(`/permit-types/${key}/workflow-tests/${id}`),
  /** Check answers on the server. With `form`, the form being edited (unsaved) is used; else the draft, else the current version. */
  validateAnswers: (key: string, answers: Record<string, unknown>, form?: ConfigContent["form"]) =>
    call<AnswersCheck>(cfg(`/permit-types/${key}/validate-answers`), json(form ? { answers, form } : { answers })),
  configVersion: (key: string, number: number) => call<ConfigVersion>(cfg(`/permit-types/${key}/versions/${number}`)),
  /** The published version as YAML text (for a download). */
  exportVersion: async (key: string, number: number) => {
    const reply = await fetch(`${API}${cfg(`/permit-types/${key}/versions/${number}/export`)}`, { credentials: "include", headers: active ? { "X-Jurisdiction": active.slug } : {} });
    if (!reply.ok) throw new Error(`Request failed (${reply.status})`);
    return reply.text();
  },
  settings: () => call<SettingsState>(cfg("/settings")),
  saveSettings: (content: SettingsContent, baseVersion: number) => call<SettingsState>(cfg("/settings"), { ...json({ content, base_version: baseVersion }), method: "PUT" }),
  dataUsePreview: () => call<DataUsePreview>("/data-use/preview"),
  settingsHistory: () => call<SettingsVersion[]>(cfg("/settings/history")),
  adoptedOn: (date: string) => call<AdoptedOn>(cfg(`/settings/adopted?date=${encodeURIComponent(date)}`)),
  numberPreview: (permitType: string, format?: string, prefix?: string) => {
    const q = new URLSearchParams({ permit_type: permitType });
    if (format) q.set("format", format);
    if (prefix) q.set("prefix", prefix);
    return call<NumberPreview>(cfg(`/settings/numbering/preview?${q}`));
  },
  uploadLogo: (file: File) => {
    const body = new FormData();
    body.append("file", file);
    return call<SettingsState>(cfg("/settings/logo"), { method: "POST", body });
  },
  /** The county's logo for an <img> (it cannot send headers: the county goes in the query; `sha` busts the cache when the logo changes). */
  logoUrl: (sha: string) => `${API}${cfg("/settings/logo")}?jurisdiction=${active?.slug ?? ""}&v=${sha.slice(0, 12)}`,
  slots: (id: string) => call<ProjectSlot[]>(`/projects/${id}/slots`),
  projects: () => call<Project[]>("/projects"),
  project: (id: string) => call<ProjectDetail>(`/projects/${id}`),
  /** Intake (T4.2): staff accept a submission into review, or return it with a message the applicant sees. */
  acceptIntake: (id: string) => call<Project>(`/projects/${id}/intake/accept`, { method: "POST" }),
  returnIntake: (id: string, message: string) => call<Project>(`/projects/${id}/intake/return`, json({ message })),
  /** The review workflow (T5.1): the newest run (null before one started), run again, finish a person's step, retry a failed one. */
  workflow: (id: string) => call<WorkflowRun | null>(`/projects/${id}/workflow`),
  /** Tasks and queues (T5.2): pick up, put back, assign (a lead), and who is in each queue. */
  claimTask: (taskId: string) => call<{ ok: true }>(`/tasks/${taskId}/claim`, { method: "POST" }),
  releaseTask: (taskId: string) => call<{ ok: true }>(`/tasks/${taskId}/release`, { method: "POST" }),
  assignTask: (taskId: string, userId: string) => call<{ ok: true }>(`/tasks/${taskId}/assign`, json({ user_id: userId })),
  tasks: () => call<TaskRow[]>("/tasks"),
  /** Correct a misread value (T6.6); the answer names the checks run again and how many findings each has now (or why one failed). */
  addCorrection: (id: string, body: { target: "sheets" | "facts"; row_id: string; field: string; new_value: string | number; reason?: string }) =>
    call<{ id: string; rechecked: Record<string, number | string> }>(`/projects/${id}/corrections`, json(body)),
  withdrawCorrection: (correctionId: string) => call<{ rechecked: Record<string, number | string> }>(`/corrections/${correctionId}/withdraw`, { method: "POST" }),
  /** The corrections report PDF of a released round (T7.1): a link to open or save. */
  reportUrl: (id: string, round: number) => `${API}/projects/${id}/rounds/${round}/report?jurisdiction=${active?.slug ?? ""}`,
  applicationReportUrl: (slug: string, id: string, round: number) => `${API}/portal/${slug}/applications/${id}/rounds/${round}/report`,
  /** The code editions an application is reviewed against (T8.1). */
  codeEditions: (id: string) => call<{ stored: boolean; editions: Record<string, { edition: string; source: "county" | "override"; on?: string; reason?: string }> }>(`/projects/${id}/code-editions`),
  setCodeEdition: (id: string, code: string, edition: string, reason: string) => call<unknown>(`/projects/${id}/code-editions/${code}`, { ...json({ edition, reason }), method: "PUT" }),
  resetCodeEdition: (id: string, code: string) => call<unknown>(`/projects/${id}/code-editions/${code}`, { method: "DELETE" }),
  commentTemplates: (q = "") => call<CommentTemplate[]>(`/comment-templates${q ? `?q=${encodeURIComponent(q)}` : ""}`),
  addCommentTemplate: (body: { title: string; body: string; code: string | null; section: string | null }) => call<CommentTemplate>("/comment-templates", json(body)),
  changeCommentTemplate: (id: string, body: { title?: string; body?: string; code?: string | null; section?: string | null }) => call<CommentTemplate>(`/comment-templates/${id}`, { ...json(body), method: "PATCH" }),
  archiveCommentTemplate: (id: string) => call<void>(`/comment-templates/${id}`, { method: "DELETE" }),
  /** Download links for the county's data (T10.3): `applications`, `comments` or `timings` as CSV; one application as a ZIP. The county goes in the query (a link cannot send headers). */
  exportCsvUrl: (what: "applications" | "comments" | "timings") => `${API}/export/${what}.csv?jurisdiction=${active?.slug ?? ""}`,
  exportZipUrl: (id: string) => `${API}/projects/${id}/export.zip?jurisdiction=${active?.slug ?? ""}`,
  projectBudget: (id: string) => call<ProjectBudget>(`/projects/${id}/budget`),
  usage: (days = 30) => call<UsageSummary>(`/usage?days=${days}`),
  reportsSummary: (days = 90) => call<ReportSummary>(`/reports/summary?days=${days}`),
  approvalCheck: (id: string) => call<{ state: string; problems: string[] }>(`/projects/${id}/approval/check`),
  approval: (id: string) => call<ApprovalInfo | null>(`/projects/${id}/approval`),
  approve: (id: string) => call<ApprovalInfo>(`/projects/${id}/approve`, { method: "POST" }),
  /** A link a person can open or save: the stamped PDF (cookies go with a plain navigation; the county goes in the query for staff). */
  approvalFileUrl: (id: string, n: number) => `${API}/projects/${id}/approval/files/${n}?jurisdiction=${active?.slug ?? ""}`,
  applicationApproval: (slug: string, id: string) => call<ApprovalInfo | null>(`/portal/${slug}/applications/${id}/approval`),
  applicationApprovalFileUrl: (slug: string, id: string, n: number) => `${API}/portal/${slug}/applications/${id}/approval/files/${n}`,
  versions: (id: string) => call<VersionRow[]>(`/projects/${id}/versions`),
  compareVersions: (id: string, from: number, to: number) => call<VersionDiff>(`/projects/${id}/versions/compare?from=${from}&to=${to}`),
  roundInfo: (id: string) => call<RoundInfo>(`/projects/${id}/rounds/open`),
  releaseRound: (id: string, force = false) => call<{ round: number; comments: number; released_at: string }>(`/projects/${id}/rounds/release`, json({ force })),
  /** The applicant's corrections (T7.2): start (version n+1, a copy of the files), answer a comment, send the corrected set. */
  startCorrections: (slug: string, id: string) => call<Application>(`/portal/${slug}/applications/${id}/corrections/start`, { method: "POST" }),
  answerComment: (slug: string, id: string, commentId: string, body: string) =>
    call<{ body: string | null }>(`/portal/${slug}/applications/${id}/comments/${commentId}/answer`, { ...json({ body }), method: "PUT" }),
  resubmitApplication: (slug: string, id: string, body: { certify: boolean; name: string }) => call<Application>(`/portal/${slug}/applications/${id}/resubmit`, json(body)),
  applicationComments: (slug: string, id: string) => call<AppComment[]>(`/portal/${slug}/applications/${id}/comments`),
  comments: (id: string) => call<CommentRow[]>(`/projects/${id}/comments`),
  /** A comment or note; with `finding_id` it starts from that finding (its wording, code reference and evidence come along). */
  addComment: (id: string, body: { kind?: "comment" | "note"; body?: string; finding_id?: string; template_id?: string; markup?: { page_id: string; box: number[] } }) => call<CommentRow>(`/projects/${id}/comments`, json(body)),
  editComment: (commentId: string, body: string, baseVersion: number) => call<CommentRow>(`/comments/${commentId}`, { ...json({ body, base_version: baseVersion }), method: "PATCH" }),
  resolveComment: (commentId: string) => call<CommentRow>(`/comments/${commentId}/resolve`, { method: "POST" }),
  reopenComment: (commentId: string) => call<CommentRow>(`/comments/${commentId}/reopen`, { method: "POST" }),
  withdrawComment: (commentId: string) => call<void>(`/comments/${commentId}`, { method: "DELETE" }),
  commentRevisions: (commentId: string) => call<CommentRevision[]>(`/comments/${commentId}/revisions`),
  /** Confirm, edit (with the new sentence), dismiss (with a reason) or reopen a finding (T6.2). */
  decideFinding: (rowId: string, body: { decision: FindingDecision["decision"]; reason?: string; edited_sentence?: string }) =>
    call<FindingDecision>(`/findings/${rowId}/decision`, json(body)),
  findingHistory: (rowId: string) => call<FindingDecision[]>(`/findings/${rowId}/decisions`),
  setPriority: (projectId: string, priority: "normal" | "expedited") => call<{ priority: string }>(`/projects/${projectId}/priority`, json({ priority })),
  queues: () => call<QueueRow[]>("/queues"),
  queueStaff: () => call<{ user_id: string; name: string; email: string; role: string }[]>("/queue-staff"),
  setQueueMembers: (queue: string, userIds: string[]) => call<QueueRow[]>(`/queues/${queue}/members`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ user_ids: userIds }) }),
  workflowTemplates: () => call<WorkflowTemplate[]>("/workflow-templates"),
  runWorkflow: (id: string, template?: string) => call<WorkflowRun>(`/projects/${id}/workflow/run`, json({ template })),
  completeStep: (id: string, stepId: string) => call<WorkflowRun>(`/projects/${id}/workflow/steps/${stepId}/complete`, { method: "POST" }),
  retryStep: (id: string, stepId: string) => call<WorkflowRun>(`/projects/${id}/workflow/steps/${stepId}/retry`, { method: "POST" }),
  retryProcessing: (id: string) => call<Job>(`/projects/${id}/retry`, { method: "POST" }),
  newApplicationForm: (key: string) => call<NewApplicationForm>(`/new-application/${key}`),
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
  extract: (id: string, steps: StepKey[] = []) =>
    call<Job>(`/projects/${id}/extract${steps.length ? `?${steps.map((s) => `steps=${s}`).join("&")}` : ""}`, { method: "POST" }),
  pages: (id: string) => call<PageRow[]>(`/projects/${id}/pages`),
  page: (pageId: string) => call<PageDetail>(`/pages/${pageId}`),
  documents: (id: string) => call<DocumentRow[]>(`/projects/${id}/documents`),
  sheets: (id: string) => call<Sheet[]>(`/projects/${id}/sheets`),
  links: (id: string, kind?: "reference" | "cites") => call<LinkRow[]>(`/projects/${id}/links${kind ? `?kind=${kind}` : ""}`),
  notes: (id: string) => call<Statement[]>(`/projects/${id}/statements?kind=note`),
  regions: (id: string) => call<Region[]>(`/projects/${id}/regions`),
  facts: (id: string) => call<Fact[]>(`/projects/${id}/facts`),
  compare: (id: string) => call<CompareRow[]>(`/projects/${id}/facts/compare`),
  findings: (id: string) => call<FindingRow[]>(`/projects/${id}/findings`),
  sections: (documentId: string) => call<Section[]>(`/documents/${documentId}/sections`),
  search: (id: string, q: string) => call<SearchHit[]>(`/projects/${id}/search?q=${encodeURIComponent(q)}&limit=40`),
  /** An <img> cannot send headers, so the county goes in the query string (the cookie still identifies the user). */
  previewUrl: (pageId: string) => `${API}/pages/${pageId}/preview?jurisdiction=${active?.slug ?? ""}`,
};
