import { t } from "@/lib/i18n";
import type { MessageKey } from "@/lib/messages/en";
import { TARGETS } from "./SheetArt";
import SheetCut from "./SheetCut";

/** The workspace in one picture, built from the page's own made-up data: the checking list on the left (one finding selected), the place on the sheet boxed on the right, and the one action. Decorative
 * and not interactive; the section's sentence says what it shows. */
const ROWS = ["hero.note1", "hero.note2", "hero.note3"] as const;

export default function ReviewDesk() {
  return (
    <div className="rd" aria-hidden>
      <div className="rd__top">
        <span className="mono">{"BLD-2025-00042"}</span>
        <span className="rd__prog">{t("welcome.rd.progress")}</span>
        <span className="rd__cells">{[0, 1, 2, 3, 4, 5, 6, 7].map((i) => <i key={i} data-on={i < 2} />)}</span>
      </div>
      <div className="rd__body">
        <ul className="rd__list">
          {ROWS.map((r, i) => (
            <li key={r} data-sel={i === 0}>
              <span className="rd__mark" />
              <span>{t(`welcome.${r}` as MessageKey)}</span>
              <span className="tag tag--text">{t("welcome.rd.todo")}</span>
            </li>
          ))}
        </ul>
        <div className="rd__sheet">
          <SheetCut focus={{ x: 400, y: 60, w: 400, h: 240 }} box={TARGETS[0]} />
          <div className="rd__foot">
            <span className="mono">{t("welcome.rd.where")}</span>
            <span className="btn btn--primary btn--sm">{t("welcome.rd.next")}</span>
          </div>
        </div>
      </div>
      <p className="rd__note">{t("welcome.mm.synthetic")}</p>
    </div>
  );
}
