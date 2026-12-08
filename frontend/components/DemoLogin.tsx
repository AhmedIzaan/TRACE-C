"use client";

import { ArrowRight, Download } from "@/components/icons";
import { useEffect, useState } from "react";
import { Notice } from "@/components/ui";
import { API, api, safeNext, type DemoSample } from "@/lib/api";
import { fmtBytes } from "@/lib/format";
import { t } from "@/lib/i18n";

type Accounts = { county: string; accounts: { key: string; name: string }[] };

/** The demo accounts the server offers (T10.8), or null while asking. An empty list means demo logins are off: show the password form. */
export function useDemoAccounts() {
  const [found, setFound] = useState<Accounts | null>(null);
  useEffect(() => {
    let live = true;
    api.demoAccounts().then((r) => { if (live) setFound(r); }, () => { if (live) setFound({ county: "", accounts: [] }); });
    return () => { live = false; };
  }, []);
  return found;
}

const KNOWN = ["applicant", "reviewer", "lead", "admin"] as const;
type Known = (typeof KNOWN)[number];
const isKnown = (key: string): key is Known => (KNOWN as readonly string[]).includes(key);

/** One button per demo account: one press logs in, no password. The applicant opens the county's portal, staff the review workspace; a `next`
 *  of the right side (a permit the visitor was on the way to, a staff page) wins. The accounts are shared and writable. */
export default function DemoLogin({ found, next }: { found: Accounts; next: string | null }) {
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const portal = `/${found.county}`;
  const toPortal = !!next && (next === portal || next.startsWith(`${portal}/`));

  async function enter(key: string) {
    setBusy(key); setError("");
    try {
      await api.demoLogin(key);
      const target = key === "applicant" ? (toPortal ? safeNext(next, portal) : portal) : (next && !toPortal ? safeNext(next, "/") : "/");
      window.location.assign(target);       // a full load, so nothing of an earlier user stays in memory
    } catch (e) {
      setError((e as Error).message);
      setBusy("");
    }
  }

  return (
    <div className="demologin" role="group" aria-label={t("demo.choose")}>
      {found.accounts.map((a) => {
        const key = a.key;
        return (
          <button key={a.key} type="button" className="demologin__account" disabled={!!busy} onClick={() => enter(a.key)}>
            <span className="demologin__text">
              <span className="demologin__role">{isKnown(key) ? t(`demo.role.${key}`) : a.name}</span>
              <span className="demologin__what">{isKnown(key) ? t(`demo.what.${key}`, { name: a.name }) : t("demo.what.other")}</span>
            </span>
            <ArrowRight size={16} aria-hidden />
            {busy === a.key && <span className="sr-only">{t("demo.entering")}</span>}
          </button>
        );
      })}
      {error && <Notice tone="red" title={error} />}
    </div>
  );
}

/** The sample files a demo account may upload, each a link to download it (T10.8). Nothing when there are none. */
export function DemoSamples() {
  const [samples, setSamples] = useState<DemoSample[]>([]);
  useEffect(() => {
    let live = true;
    api.demoSamples().then((r) => { if (live) setSamples(r.samples); }, () => {});
    return () => { live = false; };
  }, []);
  if (!samples.length) return null;
  return (
    <section className="demosamples" aria-labelledby="demosamples-title">
      <h3 id="demosamples-title" className="demosamples__title">{t("demo.samples.title")}</h3>
      <p className="demosamples__sub">{t("demo.samples.sub")}</p>
      <ul className="demosamples__list">
        {samples.map((s) => (
          <li key={s.file}>
            <a href={`${API}/demo/samples/${encodeURIComponent(s.file)}`} download={s.file}>
              <Download size={16} aria-hidden /> {s.title}
            </a>
            <span className="demosamples__meta">{t("demo.samples.meta", { project: s.project, pages: s.pages, size: fmtBytes(s.size) })}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}
