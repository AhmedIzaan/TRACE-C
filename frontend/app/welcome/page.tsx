import { ArrowRight, Checkmark, Close, Edit, UserAvatar } from "@carbon/icons-react";
import type { Metadata } from "next";
import Link from "next/link";
import Illustration from "@/components/brand/Illustration";
import { Lockup, Mark } from "@/components/brand/Mark";
import ApplicantDemo from "@/components/welcome/ApplicantDemo";
import CountyDemo from "@/components/welcome/CountyDemo";
import CropThumb, { type CropKind } from "@/components/welcome/CropThumb";
import ReviewDesk from "@/components/welcome/ReviewDesk";
import { t } from "@/lib/i18n";
import type { MessageKey } from "@/lib/messages/en";
import "../styles/welcome.css";

/** The platform's own front door (not a county's page): what TRACE-C does, shown working, for a county building official deciding on a pilot. Everything claimed here exists today (docs/TICKETS.md);
 * the sheets and findings are synthetic and say so. The pilot address comes from NEXT_PUBLIC_PILOT_EMAIL and is shown only when it is set; the demo county from NEXT_PUBLIC_DEMO_COUNTY. */
export const metadata: Metadata = { title: t("welcome.meta.title"), description: t("welcome.hero.lead") };

const PILOT = (process.env.NEXT_PUBLIC_PILOT_EMAIL ?? "").trim();
const PILOT_OK = /^[^\s@<>"]+@[^\s@<>"]+\.[^\s@<>"]+$/.test(PILOT);
const DEMO = (process.env.NEXT_PUBLIC_DEMO_COUNTY ?? "").trim() || "demo";

const k = (key: string) => t(key as MessageKey);
const CHECK_CROPS: CropKind[] = ["schedule", "callout", "seal", "citation", "slot", "code"];
const range = (n: number) => Array.from({ length: n }, (_, i) => i + 1);

/** One drawing sheet of the page. The head sits beside the body by default; `top` puts it above and the body takes the full width; `band` sets the sheet on the grey ground. */
function Sheet({ code, id, title, intro, top = false, band = false, aside, children }: { code: string; id: string; title: string; intro: string; top?: boolean; band?: boolean; aside?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section id={id} className={`wl-sheet${top ? " wl-sheet--top" : ""}${band ? " wl-sheet--band" : ""}`} aria-labelledby={`${id}-title`}>
      <div className="wl-wrap wl-wrap--std">
        <div className="wl-sheet__rule" aria-hidden><span className="mono">{code}</span></div>
        <div className="wl-sheet__grid">
          <header className="wl-sheet__head">
            <h2 id={`${id}-title`} className="wl-h2">{title}</h2>
            <p className="wl-sheet__intro">{intro}</p>
            {aside}
          </header>
          <div className="wl-sheet__body">{children}</div>
        </div>
      </div>
    </section>
  );
}

function Defs({ prefix, from = 1, to, stack = false }: { prefix: string; from?: number; to: number; stack?: boolean }) {
  return (
    <dl className={`wl-defs${stack ? " wl-defs--stack" : ""}`}>
      {range(to).filter((n) => n >= from).map((n) => (
        <div key={n} className="wl-defs__row">
          <dt>{k(`welcome.${prefix}${n}.title`)}</dt>
          <dd>{k(`welcome.${prefix}${n}.text`)}</dd>
        </div>
      ))}
    </dl>
  );
}

export default function Welcome() {
  const demoHref = `/${DEMO}`;
  return (
    <>
      <header className="topbar wl-bar">
        <Link href="/welcome" className="topbar__brand"><Lockup /></Link>
        <div className="topbar__spacer" />
        <nav className="wl-nav" aria-label={t("welcome.nav.label")}>
          <a href="#checks">{t("welcome.nav.checks")}</a>
          <a href="#decides">{t("welcome.nav.decides")}</a>
          <a href="#applicants">{t("welcome.nav.applicants")}</a>
          <a href="#counties">{t("welcome.nav.counties")}</a>
        </nav>
        <Link href="/login" className="btn btn--ghost btn--sm wl-bar__login">{t("welcome.nav.staff")} <UserAvatar size={16} aria-hidden /></Link>
      </header>

      <main className="app-body wl-main" id="main" tabIndex={-1}>
        <div className="wl-hero">
          <div className="wl-wrap">
            <h1 className="wl-h1">{t("welcome.hero.title")}</h1>
            <div className="wl-hero__row">
              <p className="wl-lead">{t("welcome.hero.lead")}</p>
              <div className="wl-actions">
                {PILOT_OK ? (
                  <>
                    <a href={`mailto:${PILOT}`} className="btn btn--primary">{t("welcome.cta.pilot")} <ArrowRight size={16} aria-hidden /></a>
                    <Link href={demoHref} className="btn btn--tertiary">{t("welcome.cta.demo")} <ArrowRight size={16} aria-hidden /></Link>
                  </>
                ) : (
                  <Link href={demoHref} className="btn btn--primary">{t("welcome.cta.demo")} <ArrowRight size={16} aria-hidden /></Link>
                )}
              </div>
            </div>
          </div>
          <nav className="wl-jump" aria-label={t("welcome.jump.label")}>
            <a href="#checks">{t("welcome.nav.checks")}</a>
            <a href="#decides">{t("welcome.nav.decides")}</a>
            <a href="#applicants">{t("welcome.nav.applicants")}</a>
            <a href="#counties">{t("welcome.nav.counties")}</a>
          </nav>
          <div className="wl-wrap wl-wrap--desk"><ReviewDesk /></div>
        </div>

        <Sheet code="G-101" id="checks" title={t("welcome.checks.title")} intro={t("welcome.checks.intro")}>
          <table className="wl-table">
            <thead>
              <tr><th scope="col">{t("welcome.checks.name")}</th><th scope="col">{t("welcome.checks.compares")}</th><th scope="col">{t("welcome.checks.sample")}</th></tr>
            </thead>
            <tbody>
              {range(6).map((n) => (
                <tr key={n}>
                  <th scope="row">{k(`welcome.c${n}.name`)}</th>
                  <td>{k(`welcome.c${n}.what`)}</td>
                  <td className="wl-table__sample">
                    <CropThumb kind={CHECK_CROPS[n - 1]} decorative small />
                    <span>{k(`welcome.c${n}.sample`)}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="helper wl-note">{t("welcome.checks.note")}</p>
        </Sheet>

        <Sheet code="G-102" id="decides" title={t("welcome.decides.title")} intro={t("welcome.decides.intro")} top band>
          <ol className="wl-flow" aria-label={t("welcome.decides.draw")}>
            {range(4).map((n) => (
              <li key={n} className="wl-flow__step">
                <div className="wl-flow__art" aria-hidden>
                  {n === 1 && <CropThumb kind="callout" decorative />}
                  {n === 2 && (
                    <span className="wl-tile wl-tile--acts">
                      <span><Checkmark size={20} /></span><span><Edit size={20} /></span><span><Close size={20} /></span>
                    </span>
                  )}
                  {n === 3 && (
                    <span className="wl-tile">
                      <svg viewBox="0 0 160 100" width="160" height="100" fill="none" focusable="false">
                        <path d="M16 16h128" stroke="#161616" strokeWidth="2" /><path d="M16 24h56M104 24h40" stroke="#a8a8a8" />
                        <path d="M16 36h72" stroke="#161616" strokeWidth="4" />
                        <rect x="16" y="48" width="44" height="30" fill="#fff" stroke="#a8a8a8" /><rect x="20" y="62" width="36" height="10" fill="rgb(15 98 254 / .08)" stroke="#0f62fe" />
                        <path d="M70 52h74M70 60h60M70 68h66M70 76h40M16 90h128" stroke="#a8a8a8" />
                      </svg>
                    </span>
                  )}
                  {n === 4 && <span className="wl-tile"><Illustration scene="approved" width={118} /></span>}
                </div>
                <div className="wl-flow__rail"><span className="wl-step__node mono" aria-hidden>{n}</span></div>
                <h3 className="wl-h3">{k(`welcome.d${n}.title`)}</h3>
                <p>{k(`welcome.d${n}.text`)}</p>
              </li>
            ))}
          </ol>
        </Sheet>

        <Sheet code="G-103" id="applicants" title={t("welcome.applicants.title")} intro={t("welcome.applicants.intro")} aside={(
          <ul className="wl-points">
            {range(4).map((n) => (
              <li key={n}>
                <h3 className="wl-h4">{k(`welcome.a${n}.title`)}</h3>
                <p>{k(`welcome.a${n}.text`)}</p>
              </li>
            ))}
          </ul>
        )}>
          <ApplicantDemo />
        </Sheet>

        <Sheet code="G-104" id="counties" title={t("welcome.counties.title")} intro={t("welcome.counties.intro")} top>
          <CountyDemo />
          <div className="wl-cols">
            {([["kg2", 5, 6], ["kg3", 7, 9]] as const).map(([g, from, to]) => (
              <div key={g} className="wl-group">
                <h3 className="wl-h3 wl-group__title">{k(`welcome.${g}`)}</h3>
                <Defs prefix="k" from={from} to={to} stack />
              </div>
            ))}
          </div>
        </Sheet>

        <section className="wl-close" aria-labelledby="close-title">
          <Mark size={240} className="wl-close__mark" />
          <div className="wl-wrap wl-wrap--std wl-close__inner">
            <h2 id="close-title" className="wl-close__title">{t("welcome.close.title")}</h2>
            <p className="wl-close__text">{t("welcome.close.text")}</p>
            <div className="wl-actions">
              <Link href={demoHref} className="btn btn--primary">{t("welcome.cta.demo")} <ArrowRight size={16} aria-hidden /></Link>
              {PILOT_OK && <a href={`mailto:${PILOT}`} className="btn btn--onink">{t("welcome.cta.pilot")} <ArrowRight size={16} aria-hidden /></a>}
            </div>
          </div>
        </section>

        <footer className="wl-foot">
          <div className="wl-wrap wl-wrap--std wl-foot__inner">
            <Lockup />
            <p className="helper wl-foot__note">{t("welcome.foot.note")}</p>
            <Link href="/login" className="wl-foot__link">{t("welcome.nav.staff")}</Link>
          </div>
        </footer>
      </main>
    </>
  );
}
