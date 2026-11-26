"use client";

import { ArrowRight, Checkmark, Close, Edit } from "@carbon/icons-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { t } from "@/lib/i18n";
import type { MessageKey } from "@/lib/messages/en";
import SheetArt from "./SheetArt";

/** The page's signature: a Monday morning changing. The drawing is pinned while four steps scroll past; whichever step is nearest the middle of the screen sets the drawing's state:
 * a pile of sheets (1), laid out and read (2), a short list with the places boxed (3), decided, with the corrections letter (4). The text is always readable; the drawing is the picture. */
const STEPS = [1, 2, 3, 4] as const;
// where each of the six sheets lies in the pile (left, top in %, tilt in degrees) and in the laid-out grid; which sheets carry a finding (and where its box sits inside the sheet)
const PILE = [[31, 36, -7], [37, 38, 5], [34, 40, -2], [38, 34, 9], [32, 41, 6], [35, 38, -11]] as const;
const HITS: Record<number, [number, number, number, number]> = { 1: [52, 40, 38, 24], 3: [14, 52, 34, 22], 4: [58, 26, 28, 30] };
const ROWS = [
  { note: "hero.note1", status: "confirmed", Icon: Checkmark },
  { note: "hero.note2", status: "edited", Icon: Edit },
  { note: "hero.note3", status: "dismissed", Icon: Close },
] as const;

export default function Monday({ demoHref }: { demoHref: string }) {
  const [step, setStep] = useState(1);
  const refs = useRef<(HTMLLIElement | null)[]>([]);

  useEffect(() => {
    const seen = refs.current.filter(Boolean) as HTMLLIElement[];
    if (!seen.length || typeof IntersectionObserver === "undefined") return;
    const io = new IntersectionObserver((entries) => {
      for (const e of entries) if (e.isIntersecting) setStep(Number((e.target as HTMLElement).dataset.n));
    }, { rootMargin: "-45% 0px -45% 0px" });
    seen.forEach((el) => io.observe(el));
    return () => io.disconnect();
  }, []);

  return (
    <section id="monday" className="mon" aria-labelledby="monday-title">
      <div className="wl-wrap wl-wrap--std">
        <h2 id="monday-title" className="wl-h2 mon__title" data-reveal>{t("welcome.monday.title")}</h2>
        <div className="mon__grid">
          <ol className="mon__steps" aria-label={t("welcome.monday.aria")}>
            {STEPS.map((n) => (
              <li key={n} ref={(el) => { refs.current[n - 1] = el; }} data-n={n} data-active={step === n} className="mon__step">
                <h3 className="wl-h3 mon__h">{t(`welcome.monday.${n}.title` as MessageKey)}</h3>
                <p>{t(`welcome.monday.${n}.text` as MessageKey)}</p>
                {n === 4 && <Link href={demoHref} className="btn btn--tertiary mon__cta">{t("welcome.monday.cta")} <ArrowRight size={16} aria-hidden /></Link>}
              </li>
            ))}
          </ol>

          <div className="mon__sticky">
            <div className="mon__stage" data-step={step} aria-hidden>
              {PILE.map(([l, tp, r], i) => (
                <span key={i} className="mon__tile" style={{ ["--i" as string]: i, ["--pl" as string]: `${l}%`, ["--pt" as string]: `${tp}%`, ["--pr" as string]: `${r}deg`, ["--gl" as string]: `${(i % 3) * 34.5}%`, ["--gt" as string]: `${Math.floor(i / 3) * 27}%` }}>
                  <SheetArt />{HITS[i] && <i className="mon__hit" style={{ left: `${HITS[i][0]}%`, top: `${HITS[i][1]}%`, width: `${HITS[i][2]}%`, height: `${HITS[i][3]}%` }} />}
                </span>
              ))}
              <span className="mon__scan" />
              <ul className="mon__list">
                {ROWS.map(({ note, status, Icon }, i) => (
                  <li key={note} className="mon__row" data-s={status} style={{ ["--i" as string]: i }}>
                    <span className="mon__mark" />
                    <span className="mon__note">{t(`welcome.${note}` as MessageKey)}</span>
                    <span className="mon__status"><Icon size={16} />{t(`welcome.desk.status.${status}` as MessageKey)}</span>
                  </li>
                ))}
              </ul>
              <div className="mon__letter">
                <p className="mon__letter-title">{t("welcome.monday.letter")}</p>
                <p>{t("welcome.hero.note1")}</p>
                <p>{t("welcome.hero.note2")}</p>
                <p className="mon__letter-foot">{t("welcome.monday.left")}</p>
              </div>
            </div>
            <p className="helper mon__synthetic">{t("welcome.monday.synthetic")}</p>
          </div>
        </div>
      </div>
    </section>
  );
}
