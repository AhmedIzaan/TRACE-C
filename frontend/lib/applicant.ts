import { STATE_WORD, type AppEvent, type ApplicationState } from "./api";

/** One line on the application page: whose move it is, in the applicant's words (T3.7). */
export function turnWords(state: ApplicationState, turn: "applicant" | "county" | "none"): string {
  if (turn === "applicant") return state === "corrections_sent" ? "Your turn: the county asked for changes." : state === "returned" ? "Your turn: the county returned it." : "Your turn.";
  if (turn === "none") return state === "approved" ? "Done." : "Closed.";
  return state === "in_review" ? "With the county's reviewers." : "With the county.";
}

/** An activity event as a sentence. */
export function eventWords(e: AppEvent, slotLabel: (key: string) => string = (k) => k): string {
  const d = e.detail;
  switch (e.event) {
    case "application.draft_created": return "You started the application.";
    case "application.submitted": return `You submitted it${d.record_number ? ` (${d.record_number})` : ""}.`;
    case "application.state_changed": return d.to ? `Now: ${STATE_WORD[d.to] ?? d.to}.` : "Status changed.";
    case "file.uploaded": return `${e.by === "you" ? "You added" : "Added"} ${d.name ?? "a file"}${d.slot ? ` (${slotLabel(d.slot)})` : ""}.`;
    case "file.deleted": return `${e.by === "you" ? "You removed" : "Removed"} ${d.name ?? "a file"}${d.slot ? ` (${slotLabel(d.slot)})` : ""}.`;
    default: return e.event;
  }
}
