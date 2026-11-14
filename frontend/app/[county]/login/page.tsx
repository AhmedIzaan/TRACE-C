"use client";

import { ArrowRight, CheckmarkFilled, CircleDash } from "@carbon/icons-react";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import AuthCard from "@/components/AuthCard";
import { usePortal } from "@/components/PortalShell";
import { Notice, Tabs } from "@/components/ui";
import { api, safeNext } from "@/lib/api";

type Mode = "login" | "signup" | "forgot" | "reset-sent" | "signed-up";
const MIN_PASSWORD = 12;

/** The password rules, as the server enforces them (backend/app/auth.py), shown as the person types. "Not too common" is only known to the server. */
function Rules({ password, again }: { password: string; again: string }) {
  const rules = [
    { ok: password.length >= MIN_PASSWORD, text: `At least ${MIN_PASSWORD} characters` },
    { ok: password.length > 0 && password === again, text: "The two passwords match" },
  ];
  return (
    <ul className="rules" aria-label="Password rules">
      {rules.map((r) => (
        <li key={r.text} className={r.ok ? "rules__ok" : undefined}>
          {r.ok ? <CheckmarkFilled size={16} aria-hidden /> : <CircleDash size={16} aria-hidden />}
          <span>{r.text}<span className="sr-only">{r.ok ? " (done)" : " (not yet)"}</span></span>
        </li>
      ))}
      <li><CircleDash size={16} aria-hidden /><span>Not a common password, such as a name or &quot;password123&quot;; we check when you submit</span></li>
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
    if (mode === "signup" && password !== again) return setError("The two passwords are not the same.");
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
      <AuthCard title="You are logged in" sub={title}>
        <Notice tone="green" title={`Logged in as ${me.name}`}>{me.email}</Notice>
        <div className="form-actions auth__actions">
          <a className="btn btn--primary" href={next}>Continue <ArrowRight size={16} aria-hidden /></a>
          <button className="btn btn--ghost" onClick={async () => { await api.logout().catch(() => {}); window.location.reload(); }}>Log in as someone else</button>
        </div>
      </AuthCard>
    );
  }
  if (mode === "signed-up") {
    return (
      <AuthCard title="Check your email" sub={title}>
        <Notice tone="green" title={`We sent a verification link to ${email.trim().toLowerCase()}.`}>
          Open it to confirm your address; it works for 48 hours. Your account is ready: you can log in now.
        </Notice>
        <div className="form-actions auth__actions">
          <button className="btn btn--primary" onClick={() => go("login")}>Log in <ArrowRight size={16} aria-hidden /></button>
        </div>
      </AuthCard>
    );
  }
  if (mode === "reset-sent") {
    return (
      <AuthCard title="Check your email" sub={title}>
        <Notice tone="green" title="If that email has an account, a reset link is on its way.">The link works for one hour.</Notice>
        <div className="form-actions auth__actions"><button className="btn btn--ghost" onClick={() => go("login")}>Back to log in</button></div>
      </AuthCard>
    );
  }

  const forgot = mode === "forgot";
  return (
    <AuthCard title={forgot ? "Reset your password" : "Start your application"} sub={forgot ? "Enter your email and we send you a link." : title} error={error}>
      {!forgot && (
        <>
          <p className="helper">You only need an account to apply. Browsing what each permit needs never asks for one.</p>
          <Tabs label="Account" value={mode} onChange={go} options={[{ value: "login", label: "Log in" }, { value: "signup", label: "Create account" }]} />
        </>
      )}
      <form className="auth__form" onSubmit={submit} key={mode}>
        {mode === "signup" && (
          <label className="field">
            <span className="field__label">Your name</span>
            <input className="input" autoComplete="name" required maxLength={200} autoFocus value={name} onChange={(e) => setName(e.target.value)} />
          </label>
        )}
        <label className="field">
          <span className="field__label">Email</span>
          <input className="input" type="email" autoComplete={mode === "signup" ? "email" : "username"} required autoFocus={mode !== "signup"} value={email} onChange={(e) => setEmail(e.target.value)} />
        </label>
        {!forgot && (
          <label className="field">
            <span className="field__label">Password</span>
            <input className="input" type="password" autoComplete={mode === "signup" ? "new-password" : "current-password"} required
              minLength={mode === "signup" ? MIN_PASSWORD : undefined} value={password} onChange={(e) => setPassword(e.target.value)} />
          </label>
        )}
        {mode === "signup" && (
          <>
            <label className="field">
              <span className="field__label">Password again</span>
              <input className="input" type="password" autoComplete="new-password" required value={again} onChange={(e) => setAgain(e.target.value)} />
            </label>
            <Rules password={password} again={again} />
          </>
        )}
        <div className="form-actions auth__actions">
          <button className="btn btn--primary" disabled={busy}>
            {forgot ? "Send link" : mode === "signup" ? "Create account" : "Log in"} <ArrowRight size={16} aria-hidden />
          </button>
          {mode !== "signup" && (
            <button type="button" className="btn btn--ghost" onClick={() => go(forgot ? "login" : "forgot")}>{forgot ? "Back to log in" : "Forgot password?"}</button>
          )}
        </div>
        {mode === "signup" && <p className="helper">We email a link to confirm your address. Creating an account gives no access to county staff pages.</p>}
      </form>
    </AuthCard>
  );
}

export default function PortalLogin() {
  return <Suspense fallback={null}><Form /></Suspense>;
}
