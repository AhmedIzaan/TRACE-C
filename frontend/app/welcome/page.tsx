import { Add, ArrowRight, Calculator, Checkmark, Search, Subtract, UserAvatar } from "@carbon/icons-react";
import type { Metadata } from "next";
import Link from "next/link";
import { Lockup, Mark } from "@/components/brand/Mark";
import ChecksCarousel from "@/components/welcome/ChecksCarousel";
import CompareSlider from "@/components/welcome/CompareSlider";
import CountyDemo from "@/components/welcome/CountyDemo";
import Estimator from "@/components/welcome/Estimator";
import HeroSheet from "@/components/welcome/HeroSheet";
import Monday from "@/components/welcome/Monday";
import Odometer from "@/components/welcome/Odometer";
import PilotForm from "@/components/welcome/PilotForm";
import PilotSteps from "@/components/welcome/PilotSteps";
import Reveal from "@/components/welcome/Reveal";
import RoleTabs from "@/components/welcome/RoleTabs";
import ScrollProgress from "@/components/welcome/ScrollProgress";
import Showcase from "@/components/welcome/Showcase";
import SiteMenu from "@/components/welcome/SiteMenu";
import Statement from "@/components/welcome/Statement";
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
        <SiteMenu />
        <Link href="/login" className="btn btn--ghost btn--sm wl-bar__login">{t("welcome.nav.staff")} <UserAvatar size={16} aria-hidden /></Link>
      </header>

      <main className="app-body wl-main" id="main" tabIndex={-1}>
        <Reveal />
        <ScrollProgress />

        <p className="wl-announce">
          <span>{t("welcome.announce.text")}</span>
          <Link href={demoHref}>{t("welcome.announce.cta")} <ArrowRight size={16} aria-hidden /></Link>
        </p>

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
                <span className="wl-figs__n"><Odometer to={n} /></span>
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

        <section className="wl-sec wl-sec--statement" aria-label={t("welcome.statement.label")}>
          <div className="wl-wrap wl-wrap--std"><Statement /></div>
        </section>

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

        <section id="more" className="wl-sec" aria-labelledby="sc-title">
          <div className="wl-wrap wl-wrap--std">
            <div className="wl-sec__head" data-reveal>
              <h2 id="sc-title" className="wl-h2">{t("welcome.sc.title")}</h2>
              <p className="wl-sec__intro">{t("welcome.sc.intro")}</p>
            </div>
            <div data-reveal="scale"><Showcase /></div>
          </div>
        </section>

        <section id="checks" className="wl-sec" aria-labelledby="ck-title">
          <div className="wl-wrap wl-wrap--std">
            <div className="wl-sec__head" data-reveal>
              <h2 id="ck-title" className="wl-h2">{t("welcome.ck.title")}</h2>
              <p className="wl-sec__intro">{t("welcome.ck.intro")}</p>
            </div>
          </div>
          <div className="wl-wrap" data-reveal><ChecksCarousel /></div>
        </section>

        <section id="why" className="wl-sec" aria-labelledby="why-title">
          <div className="wl-wrap wl-wrap--std">
            <div className="why" data-reveal="scale">
              <div className="why__lead">
                <h2 id="why-title" className="wl-h2">{t("welcome.why.title")}</h2>
                <p className="wl-sec__intro">{t("welcome.why.text")}</p>
                <div className="wl-actions why__actions">{primary("btn btn--primary")}</div>
              </div>
              <ul className="why__list">
                {([{ Icon: Search, n: 1 }, { Icon: Calculator, n: 2 }, { Icon: UserAvatar, n: 3 }] as const).map(({ Icon, n }) => (
                  <li key={n}>
                    <span className="why__icon" aria-hidden><Icon size={24} /></span>
                    <div><h3 className="why__h">{k(`welcome.why.${n}.title`)}</h3><p>{k(`welcome.why.${n}.text`)}</p></div>
                  </li>
                ))}
              </ul>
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
