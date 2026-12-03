import type { ApplicationState } from "./api";

/** Where a project is, in the lists staff use: at intake, in progress with the county, waiting on the applicant, or closed. */
export type StaffListGroup = "intake" | "progress" | "waiting" | "closed";

export const staffGroup = (s: ApplicationState | null | undefined): StaffListGroup =>
  s === "intake" ? "intake"
    : s === "approved" || s === "withdrawn" || s === "expired" ? "closed"
    : s === "corrections_sent" || s === "returned" ? "waiting"
    : "progress";

export const stateTone = (s: ApplicationState) => (s === "intake" ? "blue" : s === "returned" || s === "corrections_sent" ? "yellow" : s === "approved" ? "green" : "gray");
