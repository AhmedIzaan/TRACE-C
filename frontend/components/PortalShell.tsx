"use client";

import { Building, Logout, UserAvatar } from "@/components/icons";
import Link from "next/link";
import { useParams, usePathname, useRouter } from "next/navigation";
import { createContext, Suspense, useContext, useEffect, useState, type ReactNode } from "react";
import { api, ApiError, type Me, type PublicCounty } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { t } from "@/lib/i18n";
import { CountyBadge, Lockup } from "./brand/Mark";
import NavMenu, { type NavLink } from "./NavMenu";
import PortalNav from "./portal/PortalNav";
import { Empty, LoadError, Skeleton } from "./ui";

/** What every page of a county's public portal knows: which county, its public data, who is logged in (null: nobody; undefined: not known yet). */
type Portal = { slug: string; county: PublicCounty; me: Me | null | undefined; staff: boolean };
const Ctx = createContext<Portal | null>(null);

export function usePortal(): Portal {
  const portal = useContext(Ctx);
  if (!portal) throw new Error("usePortal is used inside a county's portal");
  return portal;
}

/** For a page that is only for a person who is logged in: nobody logged in goes to the county's sign in, and comes back here afterwards. */
export function useRequireLogin() {
  const { slug, me } = usePortal();
  const router = useRouter();
  const path = usePathname();
  useEffect(() => { if (me === null) router.replace(`/${slug}/login?next=${encodeURIComponent(path)}`); }, [me, slug, path, router]);
  return me;
}

type Load = { state: "loading" } | { state: "missing" } | { state: "error"; message: string } | { state: "ok"; county: PublicCounty };

/** The frame of `/<county>/...` (T3.1): the county's own top bar (name, logo, colour; no login needed to browse) and the page. A county that
 * does not exist or is not open for applications gets one friendly "not found" page. */
function Shell({ children }: { children: ReactNode }) {
  const { county: slug } = useParams<{ county: string }>();
  const onLogin = usePathname().endsWith("/login");
  const [load, setLoad] = useState<Load>({ state: "loading" });
  const [me, setMe] = useState<Me | null | undefined>(undefined);
  const [staff, setStaff] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let live = true;
    setLoad({ state: "loading" });
    api.publicCounty(slug).then(
      (county) => { if (live) setLoad({ state: "ok", county }); },
      (e: ApiError) => { if (live) setLoad(e.status === 404 ? { state: "missing" } : { state: "error", message: e.message }); },
    );
    return () => { live = false; };
  }, [slug, attempt]);

  useEffect(() => {
    let live = true;
    (async () => {
      const user = await api.meOrNull();
      if (live) setMe(user);
      // A person who is staff in some county (and may be an applicant in this one) gets a way into the workspace.
      const roles = user ? await api.myCounties().catch(() => []) : [];
      if (live) setStaff(roles.some((c) => c.role !== "applicant"));
    })();
    return () => { live = false; };
  }, []);

  const county = load.state === "ok" ? load.county : null;
  const b = county?.branding;
  const name = b?.display_name || county?.name;
  useEffect(() => {
    document.title = name ? `${name} · ${t("portal.permits")}` : t("portal.permits");
  }, [name]);
  useEffect(() => {
    const root = document.documentElement;
    if (b?.primary_color) root.style.setProperty("--county-color", b.primary_color); else root.style.removeProperty("--county-color");
    return () => { root.style.removeProperty("--county-color"); };
  }, [b?.primary_color]);

  async function logout() {
    await api.logout().catch(() => {});
    window.location.assign(`/${slug}`);
  }

  // Signed in, the portal is a dashboard: the side menu counts what is waiting for this person in this county.
  const mine = useApi(me ? `my-applications:${me.id}` : null, () => api.myApplications());
  const waiting = (mine.data ?? []).filter((a) => a.county.slug === slug && (a.state === "corrections_sent" || a.state === "returned")).length;
  const dash = !!me && !onLogin && load.state === "ok";
  const account: NavLink[] = me ? [
    { href: `/${slug}/account`, label: t("account.title"), icon: <UserAvatar size={16} aria-hidden /> },
    ...(staff ? [{ href: "/", label: t("portal.staff"), icon: <Building size={16} aria-hidden /> }] : []),
    { label: t("portal.logout"), icon: <Logout size={16} aria-hidden />, onSelect: logout },
  ] : [];
  const contact = county?.branding;

  return (
    <>
      <header className="topbar">
        <Link href={`/${slug}`} className="topbar__brand portal__brand">
          {county && <CountyBadge name={name ?? ""} src={b?.logo ? api.publicLogoUrl(slug, b.logo) : null} size={32} />}
          <span className="portal__name">{name ?? (load.state === "missing" ? t("portal.permits") : "")}</span>
        </Link>
        <div className="topbar__spacer" />
        <div className="topbar__user">
          {me?.view_only && <span className="viewonly" title={t("demo.viewonly.help")}>{t("demo.viewonly")}</span>}
          {me === null && load.state === "ok" && !onLogin && <Link href="/login" className="portal__stafflink">{t("portal.staff.signin")}</Link>}
          {me === null && load.state === "ok" && !onLogin && <Link href={`/${slug}/login`} className="btn btn--tertiary btn--sm portal__login">{t("login.submit.login")}</Link>}
          {me && <NavMenu className="portal__account" label={<><span className="topbar__who-name">{me.name}</span><UserAvatar size={16} aria-hidden /></>} title={me.email} ariaLabel={t("account.menu", { name: me.name })} links={account} />}
        </div>
      </header>
      {dash && load.state === "ok" ? (
        <div className="pframe">
          <PortalNav county={load.county} name={name ?? ""} staff={staff} waiting={waiting} />
          <main className="app-body app-body--dash" id="main" tabIndex={-1}>
            <Ctx.Provider value={{ slug, county: load.county, me, staff }}>{children}</Ctx.Provider>
          </main>
        </div>
      ) : (
        <main className="app-body" id="main" tabIndex={-1}>
          <div className="portalpage">
            <div className="portalpage__body">
              {load.state === "loading" && <div className="portal"><Skeleton w="50%" h={40} /><Skeleton w="70%" h={14} style={{ marginTop: 16 }} /></div>}
              {load.state === "missing" && (
                <div className="portal">
                  <Empty scene="error" title={t("portal.missing.title")}>
                    {t("portal.missing.text")}
                  </Empty>
                </div>
              )}
              {load.state === "error" && <div className="portal"><LoadError what={t("portal.what")} message={load.message} onRetry={() => setAttempt((n) => n + 1)} /></div>}
              {load.state === "ok" && <Ctx.Provider value={{ slug, county: load.county, me, staff }}>{children}</Ctx.Provider>}
            </div>
            <footer className="pfoot">
              <div className="pfoot__in">
                {!onLogin && contact && (
                  <div className="pfoot__county">
                    <p className="pfoot__name">{name}</p>
                    <ul aria-label={t("county.contact.label")}>
                      {contact.contact_email && <li><a href={`mailto:${contact.contact_email}`}>{contact.contact_email}</a></li>}
                      {contact.contact_phone && <li><a href={`tel:${contact.contact_phone.replace(/[^+\d]/g, "")}`}>{contact.contact_phone}</a></li>}
                      {contact.address && <li>{contact.address}</li>}
                    </ul>
                  </div>
                )}
                <div className="pfoot__by"><Lockup compact size={18} /><span className="helper">{t("portal.foot")}</span>{me === null && <Link href="/login" className="pfoot__staff">{t("portal.staff.signin")}</Link>}</div>
              </div>
            </footer>
          </div>
        </main>
      )}
    </>
  );
}

export default function PortalShell({ children }: { children: ReactNode }) {
  return <Suspense fallback={<header className="topbar" />}><Shell>{children}</Shell></Suspense>;
}
