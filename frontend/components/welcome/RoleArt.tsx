import { t } from "@/lib/i18n";
import type { MessageKey } from "@/lib/messages/en";
import { TARGETS } from "./SheetArt";
import SheetCut from "./SheetCut";

/** A small drawn picture for each role, made from the same made-up material as the rest of the page: what a building official sees (queues and counts), what a reviewer sees (a boxed place and the three
 * choices), what an applicant gets (a corrections letter). Decorative: the list beside it says the same in words. */
const k = (key: string) => t(key as MessageKey);

export default function RoleArt({ role }: { role: "official" | "reviewer" | "applicant" }) {
  return (
    <div className={`ra ra--${role}`} aria-hidden>
      {role === "official" && (
        <>
          <ul className="ra__rows">
            {[["BLD-2025-00042", "red", "overdue"], ["BLD-2025-00045", "yellow", "today"], ["BLD-2025-00047", "gray", "soon"]].map(([id, tone, when]) => (
              <li key={id}><span className="mono">{id}</span><span className={`tag tag--text tag--${tone}`}>{k(`welcome.bento.queue.${when}`)}</span></li>
            ))}
          </ul>
          <ul className="ra__bars">
            {[["1", 78], ["2", 46], ["3", 30]].map(([i, w]) => <li key={i} style={{ ["--w" as string]: `${w}%` }}><span>{k(`welcome.bento.reports.${i}`)}</span><i /></li>)}
          </ul>
        </>
      )}
      {role === "reviewer" && (
        <>
          <SheetCut focus={{ x: 470, y: 28, w: 320, h: 192 }} box={TARGETS[0]} />
          <p className="ra__finding">{t("welcome.hero.note1")}</p>
          <ul className="ra__choices">
            {["confirm", "edit", "dismiss"].map((c) => <li key={c} className="tag tag--text">{k(`welcome.art.${c}`)}</li>)}
          </ul>
        </>
      )}
      {role === "applicant" && (
        <div className="ra__letter">
          <p className="ra__head"><b>{t("welcome.letter.county")}</b><span className="mono">{t("welcome.letter.record")}</span></p>
          <p className="ra__title">{t("welcome.monday.letter")}</p>
          <p>{t("welcome.hero.note1")}</p>
          <p>{t("welcome.hero.note2")}</p>
        </div>
      )}
      <p className="ra__note">{t("welcome.people.synthetic")}</p>
    </div>
  );
}
