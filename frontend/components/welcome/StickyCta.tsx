"use client";

import { ArrowRight } from "@carbon/icons-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { t } from "@/lib/i18n";

/** A slim action bar that appears once the hero has scrolled away and leaves again at the closing form, so the one action is always a click away but never twice on screen. */
export default function StickyCta({ href, label, demoHref, showDemo }: { href: string; label: string; demoHref: string; showDemo: boolean }) {
  const [heroGone, setHeroGone] = useState(false);
  const [atClose, setAtClose] = useState(false);

  useEffect(() => {
    const hero = document.getElementById("hero"), close = document.getElementById("pilot");
    if (!hero || typeof IntersectionObserver === "undefined") return;
    const a = new IntersectionObserver(([e]) => setHeroGone(!e.isIntersecting));
    a.observe(hero);
    const b = close ? new IntersectionObserver(([e]) => setAtClose(e.isIntersecting)) : null;
    if (close && b) b.observe(close);
    return () => { a.disconnect(); b?.disconnect(); };
  }, []);

  const show = heroGone && !atClose;
  return (
    <div className="wl-sticky" data-show={show} aria-hidden={!show} {...(!show ? { inert: true } : {})}>
      <span className="wl-sticky__label">{t("welcome.sticky.label")}</span>
      <a href={href} className="btn btn--primary btn--sm">{label} <ArrowRight size={16} aria-hidden /></a>
      {showDemo && <Link href={demoHref} className="btn btn--onink btn--sm">{t("welcome.cta.demo")}</Link>}
    </div>
  );
}
