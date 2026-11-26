import { Add, ArrowRight, Checkmark, Subtract, UserAvatar } from "@carbon/icons-react";
import type { Metadata } from "next";
import Link from "next/link";
import { Lockup, Mark } from "@/components/brand/Mark";
import JourneyStrip from "@/components/JourneyStrip";
import CountyDemo from "@/components/welcome/CountyDemo";
import Estimator from "@/components/welcome/Estimator";
import HeroSheet from "@/components/welcome/HeroSheet";
import Monday from "@/components/welcome/Monday";
import PilotForm from "@/components/welcome/PilotForm";
import Reveal from "@/components/welcome/Reveal";
import StickyCta from "@/components/welcome/StickyCta";
import { t } from "@/lib/i18n";
import type { MessageKey } from "@/lib/messages/en";
import { RESULTS } from "./results";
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
const FIGURES = ["6", "3", "0", "5"] as const;
const range = (n: number) => Array.from({ length: n }, (_, i) => i + 1);

export default function Welcome() {
  const demoHref = `/${DEMO}`;
  const primaryHref = PILOT_OK ? "#pilot" : demoHref;
  const primaryLabel = PILOT_OK ? t("welcome.cta.pilot") : t("welcome.cta.demo");
  const primary = (cls: string) => PILOT_OK
    ? <a href={primaryHref} className={cls}>{primaryLabel} <ArrowRight size={16} aria-hidden /></a>
    : <Link href={primaryHref} className={cls}>{primaryLabel} <ArrowRight size={16} aria-hidden /></Link>;

  return (
    <>
      <header className="topbar wl-bar">
        <Link href="/welcome" className="topbar__brand"><Lockup /></Link>
        <div className="topbar__spacer" />
        <nav className="wl-nav" aria-label={t("welcome.nav.label")}>
          <a href="#monday">{t("welcome.nav.how")}</a>
          <a href="#county">{t("welcome.nav.county")}</a>
          <a href="#faq">{t("welcome.nav.faq")}</a>
        </nav>
        <Link href="/login" className="btn btn--ghost btn--sm wl-bar__login">{t("welcome.nav.staff")} <UserAvatar size={16} aria-hidden /></Link>
      </header>

      <main className="app-body wl-main" id="main" tabIndex={-1}>
        <Reveal />

        <section id="hero" className="wl-hero">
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
                  {primary("btn btn--primary")}
                  {PILOT_OK && <Link href={demoHref} className="btn btn--tertiary">{t("welcome.cta.demo")}</Link>}
                </div>
                <p className="wl-assure">{t("welcome.hero.assure")}</p>
              </div>
              <HeroSheet />
            </div>
          </div>
        </section>

        <div className="wl-wrap wl-wrap--std">
          <ul className="wl-figs" aria-label={t("welcome.proof.label")}>
            {FIGURES.map((n, i) => (
              <li key={i} data-reveal data-reveal-delay={i * 90}>
                <span className="wl-figs__n">{n}</span>
                <span className="wl-figs__l">{k(`welcome.proof.${i + 1}`)}</span>
              </li>
            ))}
          </ul>
          <p className="helper wl-figs__note">{t("welcome.proof.note")}</p>
          {RESULTS.length > 0 && (
            <div className={`wl-results${RESULTS.some((r) => r.example) ? " wl-results--example" : ""}`} data-reveal>
              <h2 className="wl-h3">{RESULTS.some((r) => r.example) ? t("welcome.results.example") : t("welcome.results.title")}</h2>
              <ul className="wl-figs wl-figs--ex">
                {RESULTS.map((r) => (
                  <li key={r.label}>
                    <span className="wl-figs__n">{r.value}</span>
                    <span className="wl-figs__l">{r.label}</span>
                    {r.example && <span className="wl-results__tag">{t("welcome.results.tag")}</span>}
                    <span className="helper">{r.source}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>

        <Monday demoHref={demoHref} />

        <section className="wl-sec" aria-labelledby="both-title">
          <div className="wl-wrap wl-wrap--std">
            <h2 id="both-title" className="wl-h2" data-reveal>{t("welcome.both.title")}</h2>
            <div className="wl-both">
              <div data-reveal>
                <h3 className="wl-h3">{t("welcome.both.staff")}</h3>
                <ul className="wl-ticks">{range(3).map((n) => <li key={n}>{k(`welcome.both.staff.${n}`)}</li>)}</ul>
              </div>
              <div data-reveal data-reveal-delay="120">
                <h3 className="wl-h3">{t("welcome.both.app")}</h3>
                <div className="wl-both__journey"><JourneyStrip state="corrections_sent" turn="applicant" /></div>
                <ul className="wl-ticks">{range(3).map((n) => <li key={n}>{k(`welcome.both.app.${n}`)}</li>)}</ul>
              </div>
            </div>
          </div>
        </section>

        <section id="county" className="wl-sec wl-sec--band" aria-labelledby="county-title">
          <div className="wl-wrap wl-wrap--std">
            <div className="wl-sec__head" data-reveal>
              <h2 id="county-title" className="wl-h2">{t("welcome.county.title")}</h2>
              <p className="wl-sec__intro">{t("welcome.county.intro")}</p>
            </div>
            <div data-reveal><CountyDemo /></div>
          </div>
        </section>

        <section id="estimate" className="wl-sec" aria-labelledby="est-title">
          <div className="wl-wrap wl-wrap--std">
            <div className="wl-sec__head" data-reveal>
              <h2 id="est-title" className="wl-h2">{t("welcome.est.title")}</h2>
              <p className="wl-sec__intro">{t("welcome.est.intro")}</p>
            </div>
            <div data-reveal><Estimator href={primaryHref} label={PILOT_OK ? t("welcome.est.cta.pilot") : t("welcome.est.cta.demo")} /></div>
          </div>
        </section>

        <section id="faq" className="wl-sec" aria-labelledby="faq-title">
          <div className="wl-wrap wl-wrap--std">
            <div className="wl-faq">
              <h2 id="faq-title" className="wl-h2" data-reveal>{t("welcome.faq.title")}</h2>
              <div className="wl-faq__list" data-reveal>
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
            {PILOT_OK ? (
              <div className="wl-pilot__grid">
                <div className="wl-pilot__text">
                  <h2 id="pilot-title" className="wl-pilot__title">{t("welcome.pilot.title")}</h2>
                  <p className="wl-pilot__lead">{t("welcome.pilot.text")}</p>
                  <Link href={demoHref} className="btn btn--onink">{t("welcome.cta.demo")} <ArrowRight size={16} aria-hidden /></Link>
                </div>
                <PilotForm address={PILOT} />
              </div>
            ) : (
              <div className="wl-pilot__text wl-pilot__text--solo">
                <h2 id="pilot-title" className="wl-pilot__title">{t("welcome.pilot.demo.title")}</h2>
                <p className="wl-pilot__lead">{t("welcome.pilot.demo.text")}</p>
                <Link href={demoHref} className="btn btn--primary">{t("welcome.cta.demo")} <ArrowRight size={16} aria-hidden /></Link>
              </div>
            )}
          </div>
        </section>

        <footer className="wl-foot">
          <div className="wl-wrap wl-wrap--std wl-foot__inner">
            <Lockup />
            <p className="helper wl-foot__note">{t("welcome.foot.note")}</p>
            <Link href="/login" className="wl-foot__link">{t("welcome.nav.staff")}</Link>
          </div>
        </footer>

        <StickyCta href={primaryHref} label={primaryLabel} demoHref={demoHref} showDemo={PILOT_OK} />
      </main>
    </>
  );
}
