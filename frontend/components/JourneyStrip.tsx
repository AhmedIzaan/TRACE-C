import { Checkmark } from "@carbon/icons-react";
import type { ApplicationState } from "@/lib/api";
import { t } from "@/lib/i18n";

/** Where an application is, in five squares: draft, submitted, county check, review, decision. The current step is the blue one and says whose move it is; finished steps are ink with a check;
 * a closed application (withdrawn, expired) ends on its last step. Compact: the squares and the current word only (for lists). */
const STEPS = ["draft", "submitted", "check", "review", "decision"] as const;
type Step = (typeof STEPS)[number];

const AT: Record<ApplicationState, { step: Step; done?: boolean }> = {
  draft: { step: "draft" }, submitted: { step: "submitted" }, processing: { step: "submitted" }, resubmitted: { step: "submitted" },
  intake: { step: "check" }, returned: { step: "check" }, in_review: { step: "review" }, corrections_sent: { step: "review" },
  approved: { step: "decision", done: true }, withdrawn: { step: "decision", done: true }, expired: { step: "decision", done: true },
};

export default function JourneyStrip({ state, turn, compact = false }: { state: ApplicationState; turn: "applicant" | "county" | "none"; compact?: boolean }) {
  const at = AT[state];
  const here = STEPS.indexOf(at.step);
  const attention = turn === "applicant";
  const word = (s: Step) => (s === "decision" && state === "withdrawn" ? t("journey.withdrawn") : s === "decision" && state === "expired" ? t("journey.expired") : t(`journey.${s}`));
  return (
    <ol className={`journey${compact ? " journey--compact" : ""}`} aria-label={t("journey.label")}>
      {STEPS.map((s, i) => {
        const status = i < here || (i === here && at.done) ? "done" : i === here ? "current" : "todo";
        return (
          <li key={s} className="journey__step" data-status={status} data-attention={status === "current" && attention ? "true" : undefined} aria-current={status === "current" ? "step" : undefined}>
            <span className="journey__node" aria-hidden>{status === "done" ? <Checkmark size={compact ? 12 : 16} /> : null}</span>
            <span className="journey__word">{word(s)}</span>
            <span className="sr-only">{status === "done" ? t("journey.done") : status === "current" ? t("journey.current") : t("journey.todo")}</span>
          </li>
        );
      })}
    </ol>
  );
}
