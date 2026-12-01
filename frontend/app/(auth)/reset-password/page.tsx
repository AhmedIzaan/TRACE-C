"use client";

import { ArrowRight } from "@/components/icons";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import AuthCard from "@/components/AuthCard";
import PasswordField from "@/components/PasswordField";
import { api, loginHref } from "@/lib/api";
import { t } from "@/lib/i18n";

function ResetForm() {
  const params = useSearchParams();
  const token = params.get("token") ?? "";
  const login = loginHref(params.get("county"));
  const newLink = `${login}?mode=forgot`;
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
      <AuthCard scene="error" title={t("auth.broken.title")} sub={t("reset.no_token.text")}>
        <Link href={newLink} className="btn btn--primary signin__wide">{t("reset.request")} <ArrowRight size={16} aria-hidden /></Link>
        <p className="signin__alt"><Link href={login}>{t("login.back")}</Link></p>
      </AuthCard>
    );
  }
  if (done) {
    return (
      <AuthCard scene="done" title={t("reset.done.title")} sub={t("reset.done.text")}>
        <Link href={login} className="btn btn--primary signin__wide">{t("login.submit.login")} <ArrowRight size={16} aria-hidden /></Link>
      </AuthCard>
    );
  }
  return (
    <AuthCard title={t("reset.title")} sub={t("reset.sub")} error={error} foot={<p><Link href={newLink}>{t("reset.expired")}</Link></p>}>
      <form className="auth__form" onSubmit={submit}>
        <PasswordField label={t("reset.new")} value={password} onChange={setPassword} autoComplete="new-password" minLength={12} autoFocus />
        <PasswordField label={t("reset.again")} value={again} onChange={setAgain} autoComplete="new-password" minLength={12} />
        <button className="btn btn--primary signin__wide" disabled={busy}>{t("reset.submit")} <ArrowRight size={16} aria-hidden /></button>
      </form>
    </AuthCard>
  );
}

export default function ResetPassword() {
  return <Suspense fallback={null}><ResetForm /></Suspense>;
}
