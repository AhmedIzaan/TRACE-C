"use client";

import { ArrowLeft, ArrowRight } from "@carbon/icons-react";
import { useEffect, useRef, useState } from "react";
import { t } from "@/lib/i18n";
import type { MessageKey } from "@/lib/messages/en";
import SheetCut from "./SheetCut";
import { TARGETS, type Box } from "./SheetArt";

/** The six checks as a row of cards you can scroll, step with the arrows, or jump to with the dots. Each card shows a drawn cut of the sample sheet with the checked place boxed, and one plain sentence.
 * It is a plain scrolling list underneath (scroll-snap), so it works by swipe, wheel, keyboard and with no script. */
const CARDS: { focus: Box; box: Box }[] = [
  { focus: { x: 470, y: 28, w: 320, h: 192 }, box: TARGETS[0] },
  { focus: { x: 290, y: 90, w: 220, h: 132 }, box: TARGETS[1] },
  { focus: { x: 580, y: 292, w: 210, h: 126 }, box: TARGETS[2] },
  { focus: { x: 470, y: 180, w: 320, h: 192 }, box: { x: 496, y: 206, w: 262, h: 20 } },
  { focus: { x: 480, y: 300, w: 300, h: 180 }, box: { x: 520, y: 412, w: 120, h: 52 } },
  { focus: { x: 470, y: 180, w: 320, h: 192 }, box: { x: 496, y: 232, w: 220, h: 14 } },
];
const k = (key: string) => t(key as MessageKey);

export default function ChecksCarousel() {
  const track = useRef<HTMLUListElement>(null);
  const [at, setAt] = useState(0);

  useEffect(() => {
    const el = track.current;
    if (!el) return;
    const on = () => {
      const kids = Array.from(el.children) as HTMLElement[];
      const mid = el.scrollLeft + el.clientWidth / 2;
      let best = 0, d = Infinity;
      kids.forEach((c, i) => { const dist = Math.abs(c.offsetLeft + c.clientWidth / 2 - mid); if (dist < d) { d = dist; best = i; } });
      setAt(best);
    };
    on();
    el.addEventListener("scroll", on, { passive: true });
    return () => el.removeEventListener("scroll", on);
  }, []);

  const go = (i: number) => {
    const el = track.current;
    const kid = el?.children[Math.max(0, Math.min(CARDS.length - 1, i))] as HTMLElement | undefined;
    if (el && kid) el.scrollTo({ left: kid.offsetLeft - (el.clientWidth - kid.clientWidth) / 2, behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  };

  return (
    <div className="ck">
      <ul className="ck__track" ref={track} role="list" aria-label={t("welcome.ck.aria")} tabIndex={0}>
        {CARDS.map((c, i) => (
          <li key={i} className="ck__card" data-on={at === i}>
            <SheetCut focus={c.focus} box={c.box} />
            <h3 className="wl-h4">{k(`welcome.ck.${i + 1}.title`)}</h3>
            <p>{k(`welcome.ck.${i + 1}.text`)}</p>
          </li>
        ))}
      </ul>
      <div className="ck__nav">
        <div className="ck__dots">
          {CARDS.map((_, i) => <button key={i} type="button" className="ck__dot" aria-label={t("welcome.ck.dot", { n: i + 1, total: CARDS.length })} aria-current={at === i} onClick={() => go(i)} />)}
        </div>
        <div className="ck__arrows">
          <button type="button" className="btn btn--tertiary btn--icon btn--lg" aria-label={t("welcome.ck.prev")} onClick={() => go(at - 1)} disabled={at === 0}><ArrowLeft size={20} aria-hidden /></button>
          <button type="button" className="btn btn--tertiary btn--icon btn--lg" aria-label={t("welcome.ck.next")} onClick={() => go(at + 1)} disabled={at === CARDS.length - 1}><ArrowRight size={20} aria-hidden /></button>
        </div>
      </div>
    </div>
  );
}
