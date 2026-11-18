"use client";

import { ArrowRight, CheckmarkFilled, CircleDash } from "@carbon/icons-react";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import AuthCard from "@/components/AuthCard";
import { usePortal } from "@/components/PortalShell";
import { Notice, Tabs } from "@/components/ui";
import { api, safeNext } from "@/lib/api";
import { t } from "@/lib/i18n";

type Mode = "login" | "signup" | "forgot" | "reset-sent" | "signed-up";
const MIN_PASSWORD = 12;

/** The password rules, as the server enforces them (backend/app/auth.py), shown as the person types. "Not too common" is only known to the server. */
function Rules({ password, again }: { password: string; again: string }) {
  const rules = [
    { ok: password.length >= MIN_PASSWORD, text: t("login.rule.length", { n: MIN_PASSWORD }) },
    { ok: password.length > 0 && password === again, text: t("login.rule.match") },
  ];
  return (
    <ul className="rules" aria-label={t("login.rules")}>
      {rules.map((r) => (
        <li key={r.text} className={r.ok ? "rules__ok" : undefined}>
          {r.ok ? <CheckmarkFilled size={16} aria-hidden /> : <CircleDash size={16} aria-hidden />}
          <span>{r.text}<span className="sr-only">{r.ok ? t("login.rule.done") : t("login.rule.todo")}</span></span>
        </li>
      ))}
      <li><CircleDash size={16} aria-hidden /><span>{t("login.rule.common")}</span></li>
    </ul>
  );
}

function Form() {
  const { slug, county, me } = usePortal();
  const params = useSearchParams();
  const home = `/${slug}`;
  const next = safeNext(params.get("next"), home);
  const [mode, setMode] = useState<Mode>(params.get("mode") === "signup" ? "signup" : "login");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [again, setAgain] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const title = county.branding.display_name || county.name;

  function go(to: Mode) { setError(""); setMode(to); }

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setError("");
    if (mode === "signup" && password !== again) return setError(t("login.mismatch"));
    setBusy(true);
    try {
      if (mode === "forgot") {
        await api.forgotPassword(email, slug);
        setMode("reset-sent");
      } else if (mode === "signup") {
        await api.signup(email, name, password, slug);
        setPassword(""); setAgain("");
        setMode("signed-up");
      } else {
        const user = await api.login(email, password);
        // A full load, so nothing of the previous user stays in memory. A platform root also enters a code first (T1.8).
        window.location.assign(user.mfa === "required" || user.mfa === "setup_required" ? `/mfa?next=${encodeURIComponent(next)}` : next);
        return;
      }
    } catch (e) {
      setError((e as Error).message);
    }
    setBusy(false);
  }

  if (me) {
    return (
      <AuthCard title={t("login.in.title")} sub={title}>
        <Notice tone="green" title={t("login.in.as", { name: me.name })}>{me.email}</Notice>
        <div className="form-actions auth__actions">
          <a className="btn btn--primary" href={next}>{t("applications.continue")} <ArrowRight size={16} aria-hidden /></a>
          <button className="btn btn--ghost" onClick={async () => { await api.logout().catch(() => {}); window.location.reload(); }}>{t("login.in.other")}</button>
        </div>
      </AuthCard>
    );
  }
  if (mode === "signed-up") {
    return (
      <AuthCard title={t("login.mail.title")} sub={title}>
        <Notice tone="green" title={t("login.signed_up.title", { email: email.trim().toLowerCase() })}>
          {t("login.signed_up.text")}
        </Notice>
        <div className="form-actions auth__actions">
          <button className="btn btn--primary" onClick={() => go("login")}>{t("login.submit.login")} <ArrowRight size={16} aria-hidden /></button>
        </div>
      </AuthCard>
    );
  }
  if (mode === "reset-sent") {
    return (
      <AuthCard title={t("login.mail.title")} sub={title}>
        <Notice tone="green" title={t("login.reset_sent.title")}>{t("login.reset_sent.text")}</Notice>
        <div className="form-actions auth__actions"><button className="btn btn--ghost" onClick={() => go("login")}>{t("login.back")}</button></div>
      </AuthCard>
    );
  }

  const forgot = mode === "forgot";
  return (
    <AuthCard title={forgot ? t("login.forgot.title") : t("login.title")} sub={forgot ? t("login.forgot.sub") : title} error={error}>
      {!forgot && (
        <>
          <p className="helper">{t("login.note")}</p>
          <Tabs label={t("login.tabs")} value={mode} onChange={go} options={[{ value: "login", label: t("login.submit.login") }, { value: "signup", label: t("login.submit.signup") }]} />
        </>
      )}
      <form className="auth__form" onSubmit={submit} key={mode}>
        {mode === "signup" && (
          <label className="field">
            <span className="field__label">{t("login.name")}</span>
            <input className="input" autoComplete="name" required maxLength={200} autoFocus value={name} onChange={(e) => setName(e.target.value)} />
          </label>
        )}
        <label className="field">
          <span className="field__label">{t("county.contact.email")}</span>
          <input className="input" type="email" autoComplete={mode === "signup" ? "email" : "username"} required autoFocus={mode !== "signup"} value={email} onChange={(e) => setEmail(e.target.value)} />
        </label>
        {!forgot && (
          <label className="field">
            <span className="field__label">{t("login.password")}</span>
            <input className="input" type="password" autoComplete={mode === "signup" ? "new-password" : "current-password"} required
              minLength={mode === "signup" ? MIN_PASSWORD : undefined} value={password} onChange={(e) => setPassword(e.target.value)} />
          </label>
        )}
        {mode === "signup" && (
          <>
            <label className="field">
              <span className="field__label">{t("login.again")}</span>
              <input className="input" type="password" autoComplete="new-password" required value={again} onChange={(e) => setAgain(e.target.value)} />
            </label>
            <Rules password={password} again={again} />
          </>
        )}
        <div className="form-actions auth__actions">
          <button className="btn btn--primary" disabled={busy}>
            {forgot ? t("login.submit.forgot") : mode === "signup" ? t("login.submit.signup") : t("login.submit.login")} <ArrowRight size={16} aria-hidden />
          </button>
          {mode !== "signup" && (
            <button type="button" className="btn btn--ghost" onClick={() => go(forgot ? "login" : "forgot")}>{forgot ? t("login.back") : t("login.forgot")}</button>
          )}
        </div>
        {mode === "signup" && <p className="helper">{t("login.signup.note")}</p>}
      </form>
    </AuthCard>
  );
}

export default function PortalLogin() {
  return <Suspense fallback={null}><Form /></Suspense>;
}
