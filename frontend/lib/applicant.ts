import { STATE_WORD, type AppEvent, type ApplicationState } from "./api";
import { t } from "./i18n";

/** One line on the application page: whose move it is, in the applicant's words (T3.7). */
export function turnWords(state: ApplicationState, turn: "applicant" | "county" | "none"): string {
  if (turn === "applicant") return state === "corrections_sent" ? t("turn.applicant.corrections_sent") : state === "returned" ? t("turn.applicant.returned") : t("turn.applicant");
  if (turn === "none") return state === "approved" ? t("turn.none.approved") : t("turn.none");
  return state === "in_review" ? t("turn.county.in_review") : t("turn.county");
}

/** An activity event as a sentence. */
export function eventWords(e: AppEvent, slotLabel: (key: string) => string = (k) => k): string {
  const d = e.detail;
  const slot = d.slot ? t("event.slot", { slot: slotLabel(d.slot) }) : "";
  const name = d.name ?? t("event.a_file");
  const you = e.by === "you";
  switch (e.event) {
    case "application.draft_created": return t("event.draft_created");
    case "application.submitted": return d.record_number ? t("event.submitted.record", { record: d.record_number }) : t("event.submitted");
    case "application.state_changed": return d.to ? t("event.state_changed", { state: STATE_WORD[d.to] ?? d.to }) : t("event.state_changed.unknown");
    case "file.uploaded": return t(you ? "event.file_uploaded.you" : "event.file_uploaded.county", { name, slot });
    case "file.deleted": return t(you ? "event.file_deleted.you" : "event.file_deleted.county", { name, slot });
    default: return e.event;
  }
}
