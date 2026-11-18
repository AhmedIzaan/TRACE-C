"use client";

import { ArrowRight } from "@carbon/icons-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import AuthCard from "@/components/AuthCard";
import { Notice } from "@/components/ui";
import { api, loginHref } from "@/lib/api";
import { t } from "@/lib/i18n";

function ResetForm() {
  const params = useSearchParams();
  const token = params.get("token") ?? "";
  const login = loginHref(params.get("county"));
  const [password, setPassword] = useState("");
  const [again, setAgain] = useState("");
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (password !== again) return setError(t("login.mismatch"));
    setBusy(true);
    setError("");
    try {
      await api.resetPassword(token, password);
      setDone(true);
    } catch (e) {
      setError((e as Error).message);
    }
    setBusy(false);
  }

  if (!token) {
    return (
      <AuthCard title={t("login.forgot.title")}>
        <Notice tone="red" title={t("auth.no_token")}>{t("reset.no_token.text")}</Notice>
        <Link href={login} className="btn btn--ghost">{t("login.submit.login")}</Link>
      </AuthCard>
    );
  }
  if (done) {
    return (
      <AuthCard title={t("reset.done.title")}>
        <Notice tone="green" title={t("reset.done")}>{t("reset.done.text")}</Notice>
        <Link href={login} className="btn btn--primary">{t("login.submit.login")} <ArrowRight size={16} aria-hidden /></Link>
      </AuthCard>
    );
  }
  return (
    <AuthCard title={t("reset.title")} sub={t("reset.sub")} error={error}>
      <form className="auth__form" onSubmit={submit}>
        <label className="field">
          <span className="field__label">{t("reset.new")}</span>
          <input className="input" type="password" autoComplete="new-password" required minLength={12} autoFocus value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
        <label className="field">
          <span className="field__label">{t("reset.again")}</span>
          <input className="input" type="password" autoComplete="new-password" required minLength={12} value={again} onChange={(e) => setAgain(e.target.value)} />
        </label>
        <div className="form-actions auth__actions">
          <button className="btn btn--primary" disabled={busy}>{t("reset.submit")} <ArrowRight size={16} aria-hidden /></button>
        </div>
      </form>
    </AuthCard>
  );
}

export default function ResetPassword() {
  return <Suspense fallback={null}><ResetForm /></Suspense>;
}
