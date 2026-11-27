import { Add, ArrowRight, Subtract } from "@/components/icons";
import type { Metadata } from "next";
import Link from "next/link";
import { Lockup, Mark } from "@/components/brand/Mark";
import ChecksGrid from "@/components/welcome/ChecksGrid";
import CountyDemo from "@/components/welcome/CountyDemo";
import HeroSheet from "@/components/welcome/HeroSheet";
import Mismatch from "@/components/welcome/Mismatch";
import Monday from "@/components/welcome/Monday";
import PilotForm from "@/components/welcome/PilotForm";
import ReviewDesk from "@/components/welcome/ReviewDesk";
import PilotSteps from "@/components/welcome/PilotSteps";
import SiteMenu from "@/components/welcome/SiteMenu";
import StickyCta from "@/components/welcome/StickyCta";
import { t } from "@/lib/i18n";
import type { MessageKey } from "@/lib/messages/en";
import { RESULTS } from "./results";

/* Only measured results appear on the page; stand-in (example) figures stay in results.ts and are not shown. */
const REAL_RESULTS = RESULTS.filter((r) => !r.example);
import "../styles/welcome.css";

/** The platform's own front door (not a county's page), for a county building official deciding whether to try it. One idea runs through it: a Monday morning changing, from a stack of PDFs to a short
 * list of boxed findings that a person decides. One action leads the page and repeats: a pilot request when the pilot address is set (NEXT_PUBLIC_PILOT_EMAIL), otherwise the demo county
 * (NEXT_PUBLIC_DEMO_COUNTY). Everything claimed exists today (docs/TICKETS.md); every sheet, finding and county shown is made up and says so. No customers, numbers or testimonials: none exist yet. */
export const metadata: Metadata = { title: t("welcome.meta.title"), description: t("welcome.hero.lead") };

const PILOT = (process.env.NEXT_PUBLIC_PILOT_EMAIL ?? "").trim();
const PILOT_OK = /^[^\s@<>"]+@[^\s@<>"]+\.[^\s@<>"]+$/.test(PILOT);
const DEMO = (process.env.NEXT_PUBLIC_DEMO_COUNTY ?? "").trim() || "demo";

const k = (key: string) => t(key as MessageKey);
// numbers counted from the product as built (docs/TICKETS.md): the six checks, three decisions, nothing sent before release, five steps for the applicant
const FIGURES = [[6, 1], [3, 2], [5, 4]] as const;
const range = (n: number) => Array.from({ length: n }, (_, i) => i + 1);

export default function Welcome() {
  const demoHref = `/${DEMO}`;
  // Demo first: a visitor looks before they commit. The pilot request is the close (and a quiet link in the hero when the address is set).
  const primaryHref = demoHref;
  const primaryLabel = t("welcome.cta.demo");

  return (
    <>
      <header className="topbar wl-bar">
        <Link href="/welcome" className="topbar__brand"><Lockup /></Link>
        <SiteMenu />
        <Link href="/login" className="wl-bar__login">{t("welcome.nav.staff")}</Link>
      </header>

      <main className="app-body wl-main" id="main" tabIndex={-1}>

        <section id="hero" className="wl-hero wl-dark">
          <div className="wl-wrap">
            <div className="wl-hero__grid">
              <div className="wl-hero__text">
                <h1 className="wl-h1">
                  <span className="wl-h1__beat">{t("welcome.hero.a")}</span>
                  <span className="wl-h1__beat">{t("welcome.hero.b")}</span>
                  <span className="wl-h1__beat">{t("welcome.hero.c")}</span>
                </h1>
                <p className="wl-lead">{t("welcome.hero.lead")}</p>
                <div className="wl-actions">
                  <Link href={primaryHref} className="btn btn--primary">{primaryLabel} <ArrowRight size={16} aria-hidden /></Link>
                  {PILOT_OK && <a href="#pilot" className="wl-textlink">{t("welcome.cta.pilot")} <ArrowRight size={16} aria-hidden /></a>}
                </div>
                <p className="wl-assure">{t("welcome.hero.assure")}</p>
              </div>
              <div className="wl-hero__media">
                <figure className="wl-hero__photo">
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img src="/welcome/hero-reviewer.jpg" width={1100} height={550} alt={t("welcome.photo.hero.alt")} fetchPriority="high" decoding="async" />
                </figure>
                <HeroSheet />
              </div>
            </div>
          </div>
        </section>

        <section id="mismatch" className="wl-sec wl-sec--blue" aria-labelledby="mm-title">
          <div className="wl-wrap wl-wrap--std">
            <div className="wl-sec__head">
              <h2 id="mm-title" className="wl-h2">{t("welcome.mm.title")}</h2>
              <p className="wl-sec__intro">{t("welcome.mm.intro")}</p>
            </div>
            <div><Mismatch /></div>
            <ul className="wl-figs" aria-label={t("welcome.proof.label")}>
              {FIGURES.map(([n, key], i) => (
                <li key={key}>
                  <span className="wl-figs__n">{n}</span>
                  <span className="wl-figs__l">{k(`welcome.proof.${key}`)}</span>
                </li>
              ))}
            </ul>
            <p className="helper wl-figs__note">{t("welcome.proof.note")}</p>
            {REAL_RESULTS.length > 0 && (
              <div className="wl-results">
                <p className="wl-results__head">{t("welcome.results.title")}</p>
                <ul className="wl-figs">
                  {REAL_RESULTS.map((r) => (
                    <li key={r.label}>
                      <span className="wl-figs__n">{r.value}</span>
                      <span className="wl-figs__l">{r.label}</span>
                      <span className="helper">{r.source}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        </section>

        <Monday />

        <section id="checks" className="wl-sec" aria-labelledby="ck-title">
          <div className="wl-wrap wl-wrap--std">
            <div className="wl-split">
              <div className="wl-sec__head">
                <h2 id="ck-title" className="wl-h2">{t("welcome.ck.title")}</h2>
                <p className="wl-sec__intro">{t("welcome.ck.intro")}</p>
              </div>
              <figure className="wl-photo">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src="/welcome/plans-hands.jpg" width={1200} height={525} alt={t("welcome.photo.hands.alt")} loading="lazy" decoding="async" />
              </figure>
            </div>
            <ChecksGrid />
          </div>
        </section>

        <section id="desk" className="wl-sec wl-sec--night" aria-labelledby="rd-title">
          <div className="wl-wrap wl-wrap--std">
            <div className="wl-sec__head">
              <h2 id="rd-title" className="wl-h2">{t("welcome.rd.title")}</h2>
              <p className="wl-sec__intro">{t("welcome.rd.intro")}</p>
            </div>
            <div><ReviewDesk /></div>
          </div>
        </section>

        <section id="county" className="wl-sec wl-sec--stone" aria-labelledby="county-title">
          <div className="wl-wrap wl-wrap--std">
            <div className="wl-split wl-split--flip">
              <div className="wl-sec__head">
                <h2 id="county-title" className="wl-h2">{t("welcome.county.title")}</h2>
                <p className="wl-sec__intro">{t("welcome.county.intro")}</p>
              </div>
              <figure className="wl-photo">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src="/welcome/plans-drawing.jpg" width={1100} height={554} alt={t("welcome.photo.drawing.alt")} loading="lazy" decoding="async" />
              </figure>
            </div>
            <div><CountyDemo /></div>
          </div>
        </section>

        <section id="faq" className="wl-sec" aria-labelledby="faq-title">
          <div className="wl-wrap wl-wrap--std">
            <div className="wl-faq">
              <h2 id="faq-title" className="wl-h2">{t("welcome.faq.title")}</h2>
              <div className="wl-faq__list">
                {range(7).map((n) => (
                  <details key={n} className="wl-q" open={n === 2}>
                    <summary><span>{k(`welcome.faq.q${n}`)}</span><Add size={20} className="wl-q__open" aria-hidden /><Subtract size={20} className="wl-q__close" aria-hidden /></summary>
                    <div className="wl-q__a">
                      <p>{n === 7 ? k(`welcome.faq.a7.${PILOT_OK ? "pilot" : "demo"}`) : k(`welcome.faq.a${n}`)}</p>
                      {n === 1 && <ul className="wl-ticks wl-ticks--tight">{range(6).map((c) => <li key={c}>{k(`welcome.faq.c${c}`)}</li>)}</ul>}
                    </div>
                  </details>
                ))}
              </div>
            </div>
          </div>
        </section>

        <section id="pilot" className="wl-pilot wl-dark" aria-labelledby="pilot-title">
          <div className="wl-wrap wl-wrap--std">
            {!PILOT_OK && <Mark size={300} className="wl-pilot__mark" />}
            <div className={PILOT_OK ? "wl-pilot__grid" : "wl-pilot__grid wl-pilot__grid--solo"}>
              <div className="wl-pilot__text">
                <h2 id="pilot-title" className="wl-pilot__title">{PILOT_OK ? t("welcome.pilot.title") : t("welcome.pilot.demo.title")}</h2>
                <p className="wl-pilot__lead">{PILOT_OK ? t("welcome.pilot.text") : t("welcome.pilot.demo.text")}</p>
                {PILOT_OK && (
                  <div className="wl-pilot__steps">
                    <h3 className="wl-h4">{t("welcome.start.title")}</h3>
                    <PilotSteps />
                  </div>
                )}
                <Link href={demoHref} className={PILOT_OK ? "btn btn--onink" : "btn btn--primary"}>{t("welcome.cta.demo")} <ArrowRight size={16} aria-hidden /></Link>
              </div>
              {PILOT_OK && <PilotForm address={PILOT} />}
            </div>
          </div>
        </section>

        <footer className="wl-foot">
          <div className="wl-wrap wl-wrap--std wl-foot__inner">
            <Lockup />
            <p className="helper wl-foot__note">{t("welcome.foot.note")}</p>
            <p className="helper wl-foot__credits">{t("welcome.credits.photos")}</p>
            <Link href="/login" className="wl-foot__link">{t("welcome.nav.staff")}</Link>
          </div>
        </footer>

        <StickyCta href={primaryHref} label={primaryLabel} demoHref={demoHref} showDemo={false} />
      </main>
    </>
  );
}
