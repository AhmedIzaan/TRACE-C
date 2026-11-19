"use client";

import { ArrowRight } from "@carbon/icons-react";
import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import AuthCard from "@/components/AuthCard";
import { Notice } from "@/components/ui";
import { api } from "@/lib/api";
import { t } from "@/lib/i18n";

function LoginForm() {
  const next = useSearchParams().get("next");
  const [mode, setMode] = useState<"login" | "forgot" | "sent">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      if (mode === "forgot") {
        await api.forgotPassword(email);
        setMode("sent");
      } else {
        const me = await api.login(email, password);
        // A full load, so nothing of the previous user stays in memory. Only paths of this site are followed.
        const target = next && next.startsWith("/") && !next.startsWith("//") ? next : me.is_platform_root ? "/platform" : "/";
        // A platform root also enters a code (or enrols) before anything else opens (T1.8).
        window.location.assign(me.mfa === "required" || me.mfa === "setup_required" ? `/mfa?next=${encodeURIComponent(target)}` : target);
        return;
      }
    } catch (e) {
      setError((e as Error).message);
    }
    setBusy(false);
  }

  if (mode === "sent") {
    return (
      <AuthCard title={t("login.mail.title")}>
        <Notice tone="green" title={t("login.reset_sent.title")}>{t("login.reset_sent.text")}</Notice>
        <button className="btn btn--ghost" onClick={() => setMode("login")}>{t("login.back")}</button>
      </AuthCard>
    );
  }
  return (
    <AuthCard title={mode === "login" ? t("login.submit.login") : t("login.forgot.title")}
      sub={mode === "login" ? t("staff.login.sub") : t("login.forgot.sub")} error={error}>
      <form className="auth__form" onSubmit={submit}>
        <label className="field">
          <span className="field__label">{t("county.contact.email")}</span>
          <input className="input" type="email" autoComplete="username" required autoFocus value={email} onChange={(e) => setEmail(e.target.value)} />
        </label>
        {mode === "login" && (
          <label className="field">
            <span className="field__label">{t("login.password")}</span>
            <input className="input" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
          </label>
        )}
        <div className="form-actions auth__actions">
          <button className="btn btn--primary" disabled={busy}>{mode === "login" ? t("login.submit.login") : t("login.submit.forgot")} <ArrowRight size={16} aria-hidden /></button>
          <button type="button" className="btn btn--ghost" onClick={() => { setError(""); setMode(mode === "login" ? "forgot" : "login"); }}>
            {mode === "login" ? t("login.forgot") : t("login.back")}
          </button>
        </div>
      </form>
      <p className="helper auth__hint">{t("login.applicant_hint")}</p>
    </AuthCard>
  );
}

export default function Login() {
  return <Suspense fallback={null}><LoginForm /></Suspense>;
}
