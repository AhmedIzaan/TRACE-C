import { t } from "@/lib/i18n";
import type { MessageKey } from "@/lib/messages/en";
import SheetArt, { TARGETS, VB } from "./SheetArt";

/** The hero's picture: a drawn sample sheet on the ink, and the three places the system would point to landing in turn, each with its plain-language note. It plays once on arrival (CSS only,
 * so the sheet and its notes are readable with no script) and drifts slower than the scroll. Made up for this page, and says so. */
const NOTES = ["hero.note1", "hero.note2", "hero.note3"] as const;
const pct = (n: number, of: number) => `${(n / of) * 100}%`;

export default function HeroSheet() {
  return (
    <figure className="hs" aria-label={t("welcome.hero.sheet")}>
      <div className="hs__sheet">
        <SheetArt />
        {TARGETS.map((b, i) => (
          <span key={i} className="hs__box" aria-hidden style={{ left: pct(b.x, VB.w), top: pct(b.y, VB.h), width: pct(b.w, VB.w), height: pct(b.h, VB.h), ["--d" as string]: `${1000 + i * 700}ms` }} />
        ))}
      </div>
      <ul className="hs__notes">
        {NOTES.map((n, i) => (
          <li key={n} className={`hs__note hs__note--${i + 1}`} style={{ ["--d" as string]: `${1150 + i * 700}ms` }}>{t(`welcome.${n}` as MessageKey)}</li>
        ))}
      </ul>
      <figcaption className="hs__cap">{t("welcome.hero.sample")}</figcaption>
    </figure>
  );
}
