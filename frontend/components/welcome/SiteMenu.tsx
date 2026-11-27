"use client";

import { ChevronDown, Menu } from "@carbon/icons-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { t } from "@/lib/i18n";
import type { MessageKey } from "@/lib/messages/en";

/** The page's navigation: two dropdowns whose items each carry a one-line description, and two plain links. On a phone the same links sit in one Menu panel. Escape and a click outside close it. */
const GROUPS = [
  { id: "how", links: [["1", "#monday"], ["2", "#checks"], ["3", "#why"]] },
  { id: "who", links: [["1", "#people"], ["2", "#people"], ["3", "#people"]] },
] as const;
const k = (key: string) => t(key as MessageKey);

export default function SiteMenu() {
  const [open, setOpen] = useState<string | null>(null);
  const root = useRef<HTMLElement>(null);

  useEffect(() => {
    const away = (e: MouseEvent) => { if (root.current && !root.current.contains(e.target as Node)) setOpen(null); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(null); };
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", away); document.removeEventListener("keydown", esc); };
  }, []);

  const panel = (id: string, links: readonly (readonly [string, string])[]) => (
    <ul className="sm__panel" id={`sm-${id}`}>
      {links.map(([n, href]) => (
        <li key={n}>
          <a href={href} className="sm__item" onClick={() => setOpen(null)}>
            <span className="sm__title">{k(`welcome.menu.${id}.${n}`)}</span>
            <span className="sm__sub">{k(`welcome.menu.${id}.${n}.sub`)}</span>
          </a>
        </li>
      ))}
    </ul>
  );

  return (
    <nav ref={root} className="sm" aria-label={t("welcome.menu.label")}>
      <div className="sm__wide">
        {GROUPS.map((g) => (
          <div key={g.id} className="sm__group">
            <button type="button" className="sm__trigger" aria-expanded={open === g.id} aria-controls={`sm-${g.id}`} onClick={() => setOpen(open === g.id ? null : g.id)}>
              {k(`welcome.menu.${g.id}`)} <ChevronDown size={16} aria-hidden />
            </button>
            {open === g.id && panel(g.id, g.links)}
          </div>
        ))}
        <a href="#county" className="sm__link">{t("welcome.nav.county")}</a>
        <a href="#faq" className="sm__link">{t("welcome.nav.faq")}</a>
      </div>
      <div className="sm__narrow">
        <button type="button" className="sm__trigger" aria-expanded={open === "all"} aria-controls="sm-all" onClick={() => setOpen(open === "all" ? null : "all")}>
          <Menu size={16} aria-hidden /> {t("welcome.menu.open")}
        </button>
        {open === "all" && (
          <div className="sm__panel sm__panel--all" id="sm-all">
            {GROUPS.map((g) => (
              <div key={g.id}>
                <p className="sm__head">{k(`welcome.menu.${g.id}`)}</p>
                <ul>{g.links.map(([n, href]) => <li key={n}><a href={href} className="sm__item" onClick={() => setOpen(null)}><span className="sm__title">{k(`welcome.menu.${g.id}.${n}`)}</span></a></li>)}</ul>
              </div>
            ))}
            <ul><li><a href="#county" className="sm__item" onClick={() => setOpen(null)}><span className="sm__title">{t("welcome.nav.county")}</span></a></li><li><a href="#faq" className="sm__item" onClick={() => setOpen(null)}><span className="sm__title">{t("welcome.nav.faq")}</span></a></li><li><Link href="/login" className="sm__item"><span className="sm__title">{t("welcome.nav.staff")}</span></Link></li></ul>
          </div>
        )}
      </div>
    </nav>
  );
}
