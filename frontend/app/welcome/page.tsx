import { Add, ArrowRight, Checkmark, Subtract, UserAvatar } from "@carbon/icons-react";
import type { Metadata } from "next";
import Link from "next/link";
import Illustration from "@/components/brand/Illustration";
import { Lockup, Mark } from "@/components/brand/Mark";
import JourneyStrip from "@/components/JourneyStrip";
import CompareSlider from "@/components/welcome/CompareSlider";
import CountUp from "@/components/welcome/CountUp";
import CountyDemo from "@/components/welcome/CountyDemo";
import Estimator from "@/components/welcome/Estimator";
import HeroSheet from "@/components/welcome/HeroSheet";
import Monday from "@/components/welcome/Monday";
import PilotForm from "@/components/welcome/PilotForm";
import PilotSteps from "@/components/welcome/PilotSteps";
import Reveal from "@/components/welcome/Reveal";
import RoleTabs from "@/components/welcome/RoleTabs";
import ScrollProgress from "@/components/welcome/ScrollProgress";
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
const FIGURES = [6, 3, 0, 5] as const;
const range = (n: number) => Array.from({ length: n }, (_, i) => i + 1);

/** Everything around the review: six tiles of different sizes and tints, each with a small drawn picture of the thing. Sample data, made up for the page. */
function Bento() {
  return (
    <div className="bt">
      <article className="bt__tile bt__tile--letter" data-tone="blue" data-reveal="left">
        <div className="bt__copy"><h3 className="bt__h">{t("welcome.bento.letter.title")}</h3><p>{t("welcome.bento.letter.text")}</p></div>
        <div className="bt__vis bt__letter" aria-hidden>
          <p className="bt__letter-head"><b>{t("welcome.letter.county")}</b><span className="mono">{t("welcome.letter.record")}</span></p>
          <p className="bt__letter-title">{t("welcome.monday.letter")}</p>
          <p>{t("welcome.hero.note1")}</p>
          <p>{t("welcome.hero.note2")}</p>
        </div>
      </article>
      <article className="bt__tile bt__tile--queue" data-tone="white" data-reveal="right">
        <div className="bt__copy"><h3 className="bt__h">{t("welcome.bento.queue.title")}</h3><p>{t("welcome.bento.queue.text")}</p></div>
        <ul className="bt__vis bt__rows" aria-hidden>
          {[["BLD-2025-00042", "red", "overdue"], ["BLD-2025-00045", "yellow", "today"], ["BLD-2025-00047", "gray", "soon"]].map(([id, tone, when]) => (
            <li key={id}><span className="mono">{id}</span><span className={`tag tag--${tone}`}>{k(`welcome.bento.queue.${when}`)}</span></li>
          ))}
        </ul>
      </article>
      <article className="bt__tile bt__tile--stamp" data-tone="green" data-reveal="scale">
        <div className="bt__vis bt__stamp" aria-hidden><Illustration scene="approved" width={150} /></div>
        <div className="bt__copy"><h3 className="bt__h">{t("welcome.bento.stamp.title")}</h3><p>{t("welcome.bento.stamp.text")}</p></div>
      </article>
      <article className="bt__tile bt__tile--reports" data-tone="white" data-reveal="scale" data-reveal-delay="90">
        <div className="bt__copy"><h3 className="bt__h">{t("welcome.bento.reports.title")}</h3><p>{t("welcome.bento.reports.text")}</p></div>
        <ul className="bt__vis bt__bars" aria-hidden>
          {[["1", 78], ["2", 46], ["3", 30]].map(([n, w]) => (
            <li key={n} style={{ ["--w" as string]: `${w}%` }}><span>{k(`welcome.bento.reports.${n}`)}</span><i /></li>
          ))}
        </ul>
      </article>
      <article className="bt__tile bt__tile--data" data-tone="white" data-reveal="scale" data-reveal-delay="180">
        <div className="bt__vis bt__files" aria-hidden><Illustration scene="sheets" width={150} /></div>
        <div className="bt__copy"><h3 className="bt__h">{t("welcome.bento.data.title")}</h3><p>{t("welcome.bento.data.text")}</p></div>
      </article>
      <article className="bt__tile bt__tile--app" data-tone="white" data-reveal>
        <div className="bt__copy"><h3 className="bt__h">{t("welcome.bento.app.title")}</h3><p>{t("welcome.bento.app.text")}</p></div>
        <div className="bt__vis bt__journey"><JourneyStrip state="corrections_sent" turn="applicant" /></div>
      </article>
    </div>
  );
}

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
        <ScrollProgress />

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
                <span className="wl-figs__n"><CountUp to={n} /></span>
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

        <section id="people" className="wl-sec" aria-labelledby="people-title">
          <div className="wl-wrap wl-wrap--std">
            <div className="wl-sec__head" data-reveal>
              <h2 id="people-title" className="wl-h2">{t("welcome.people.title")}</h2>
              <p className="wl-sec__intro">{t("welcome.people.intro")}</p>
            </div>
            <div data-reveal="scale"><RoleTabs /></div>
          </div>
        </section>

        <Monday demoHref={demoHref} />

        <section id="compare" className="wl-sec" aria-labelledby="cmp-title">
          <div className="wl-wrap wl-wrap--std">
            <div className="wl-sec__head" data-reveal>
              <h2 id="cmp-title" className="wl-h2">{t("welcome.cmp.title")}</h2>
              <p className="wl-sec__intro">{t("welcome.cmp.intro")}</p>
            </div>
            <div data-reveal="scale"><CompareSlider /></div>
            <div className="wl-callouts">
              <p className="co co--green" data-reveal="left"><b>{t("welcome.cmp.note1.title")}</b> {t("welcome.cmp.note1.text")}</p>
              <p className="co co--purple" data-reveal="right"><b>{t("welcome.cmp.note2.title")}</b> {t("welcome.cmp.note2.text")}</p>
            </div>
          </div>
        </section>

        <section id="more" className="wl-sec" aria-labelledby="bento-title">
          <div className="wl-wrap wl-wrap--std">
            <div className="wl-sec__head" data-reveal>
              <h2 id="bento-title" className="wl-h2">{t("welcome.bento.title")}</h2>
              <p className="wl-sec__intro">{t("welcome.bento.intro")}</p>
              <p className="helper">{t("welcome.bento.synthetic")}</p>
            </div>
            <Bento />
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

        <section id="start" className="wl-sec wl-sec--band wl-sec--yellow" aria-labelledby="start-title">
          <div className="wl-wrap wl-wrap--std">
            <div className="ps-grid">
              <div>
                <div className="wl-sec__head" data-reveal>
                  <h2 id="start-title" className="wl-h2">{t("welcome.start.title")}</h2>
                  <p className="wl-sec__intro">{t("welcome.start.intro")}</p>
                </div>
                <PilotSteps />
              </div>
              <figure className="ps-photo" data-reveal="right">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src="/welcome/women-blueprints.jpg" width={1400} height={933} alt={t("welcome.start.alt")} loading="lazy" decoding="async" />
              </figure>
            </div>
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
            <p className="helper wl-foot__credits">{t("welcome.credits.photos")}</p>
            <Link href="/login" className="wl-foot__link">{t("welcome.nav.staff")}</Link>
          </div>
        </footer>

        <StickyCta href={primaryHref} label={primaryLabel} demoHref={demoHref} showDemo={PILOT_OK} />
      </main>
    </>
  );
}
