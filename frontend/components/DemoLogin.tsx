"use client";

import { ArrowRight } from "@/components/icons";
import { useEffect, useState } from "react";
import { Notice } from "@/components/ui";
import { api } from "@/lib/api";
import { t } from "@/lib/i18n";

type Account = { key: string; name: string };

const words = (a: Account) =>
  a.key === "applicant" ? t("demo.as.applicant") : a.key === "lead" ? t("demo.as.lead") : a.key === "reviewer" ? t("demo.as.reviewer") : t("demo.as.other", { name: a.name });

/** "Try a demo account": one button for each demo account the server offers on this door (none when demo logins are off). One press logs
 *  in with no password, and the session is view only: the server refuses every change. */
export default function DemoLogin({ door, next }: { door: "staff" | "applicant"; next: string }) {
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    let live = true;
    api.demoAccounts().then((r) => { if (live) setAccounts(r.accounts); }, () => {});      // no list: no buttons, the form works as ever
    return () => { live = false; };
  }, []);
  const here = accounts.filter((a) => (a.key === "applicant") === (door === "applicant"));
  if (!here.length) return null;

  async function enter(key: string) {
    setBusy(key); setError("");
    try {
      await api.demoLogin(key);
      window.location.assign(next);       // a full load, so nothing of an earlier user stays in memory
    } catch (e) {
      setError((e as Error).message);
      setBusy("");
    }
  }

  return (
    <section className="demologin" aria-labelledby="demologin-title">
      <h2 id="demologin-title" className="demologin__title">{t("demo.title")}</h2>
      <p className="demologin__sub">{t("demo.sub")}</p>
      {here.map((a) => (
        <button key={a.key} type="button" className="btn btn--tertiary signin__wide" disabled={!!busy} onClick={() => enter(a.key)}>
          {words(a)} <ArrowRight size={16} aria-hidden />
        </button>
      ))}
      {error && <Notice tone="red" title={error} />}
    </section>
  );
}
