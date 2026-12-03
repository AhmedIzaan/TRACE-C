"use client";

import { Add, Building, Dashboard, Document, UserAvatar } from "@/components/icons";
import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { Lockup } from "@/components/brand/Mark";
import type { PublicCounty } from "@/lib/api";
import { t } from "@/lib/i18n";

/** The applicant's side menu: the four places they go, then who to ask. It narrows to icons while the form is open, and on a phone it is
 *  the bar at the bottom. */
export default function PortalNav({ county, name, staff, waiting }: { county: PublicCounty; name: string; staff: boolean; waiting: number }) {
  const path = usePathname();
  const slug = county.slug;
  const rail = path.endsWith("/edit");
  const b = county.branding;
  const links: { href: string; label: string; short: string; icon: ReactNode; current: boolean; count?: number }[] = [
    { href: `/${slug}`, label: t("pnav.dashboard"), short: t("pnav.dashboard.short"), icon: <Dashboard size={20} aria-hidden />, current: path === `/${slug}` },
    { href: `/${slug}/applications`, label: t("pnav.applications"), short: t("pnav.applications.short"), icon: <Document size={20} aria-hidden />, current: path.startsWith(`/${slug}/applications`), count: waiting },
    { href: `/${slug}/apply`, label: t("home.new"), short: t("pnav.new.short"), icon: <Add size={20} aria-hidden />, current: path.startsWith(`/${slug}/apply`) },
    { href: `/${slug}/account`, label: t("account.title"), short: t("pnav.account.short"), icon: <UserAvatar size={20} aria-hidden />, current: path === `/${slug}/account` },
  ];
  return (
    <div className={`pnav${rail ? " pnav--rail" : ""}`}>
      <nav aria-label={t("portal.nav")} className="pnav__nav">
        <ul>
          {links.map((l) => (
            <li key={l.href}>
              <Link href={l.href} className="pnav__link" aria-current={l.current ? "page" : undefined} title={rail ? l.label : undefined}>
                {l.icon}
                <span className="pnav__label">{l.label}</span>
                <span className="pnav__short" aria-hidden>{l.short}</span>
                {!!l.count && <span className="pnav__count">{l.count}<span className="sr-only"> {t("pnav.waiting")}</span></span>}
              </Link>
            </li>
          ))}
        </ul>
      </nav>
      <aside className="pnav__foot" aria-label={t("county.contact.label")}>
        {staff && <Link href="/" className="pnav__staff"><Building size={16} aria-hidden /> {t("portal.staff")}</Link>}
        {(b.contact_email || b.contact_phone) && (
          <div className="pnav__help">
            <p>{t("signin.help")}</p>
            {b.contact_email && <a href={`mailto:${b.contact_email}`}>{b.contact_email}</a>}
            {b.contact_phone && <a href={`tel:${b.contact_phone.replace(/[^+\d]/g, "")}`}>{b.contact_phone}</a>}
          </div>
        )}
        <div className="pnav__by" title={`${name} · ${t("portal.foot")}`}><Lockup compact size={16} /></div>
      </aside>
    </div>
  );
}
