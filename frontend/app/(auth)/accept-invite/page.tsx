"use client";

import { ArrowRight } from "@carbon/icons-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import AuthCard from "@/components/AuthCard";
import { Notice } from "@/components/ui";
import { api, ROLE_LABELS, type InvitePreview, type Me } from "@/lib/api";
import { t } from "@/lib/i18n";

type Step =
  | { kind: "loading" }
  | { kind: "invalid"; message: string }
  | { kind: "ready"; invite: InvitePreview; me: Me | null }
  | { kind: "done"; county: string; newAccount: boolean };

function Accept() {
  const token = useSearchParams().get("token") ?? "";
  const [step, setStep] = useState<Step>({ kind: "loading" });
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [again, setAgain] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!token) { setStep({ kind: "invalid", message: t("invite.no_token") }); return; }
    let live = true;
    (async () => {
      try {
        const invite = await api.invitePreview(token);
        const me = invite.has_account ? await api.meOrNull() : null;
        if (live) setStep({ kind: "ready", invite, me });
      } catch (e) {
        if (live) setStep({ kind: "invalid", message: (e as Error).message });
      }
    })();
    return () => { live = false; };
  }, [token]);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (step.kind !== "ready") return;
    if (!step.invite.has_account && password !== again) return setError(t("login.mismatch"));
    setBusy(true);
    setError("");
    try {
      const done = await api.inviteAccept(token, step.invite.has_account ? undefined : name, step.invite.has_account ? undefined : password);
      setStep({ kind: "done", county: done.county_name, newAccount: done.new_account });
    } catch (e) {
      setError((e as Error).message);
    }
    setBusy(false);
  }

  async function logout() {
    await api.logout().catch(() => {});
    window.location.reload();
  }

  if (step.kind === "loading") return <AuthCard title={t("invite.title")} sub={t("invite.checking")} />;
  if (step.kind === "invalid") {
    return (
      <AuthCard title={t("invite.title")}>
        <Notice tone="red" title={step.message} />
        <Link href="/login" className="btn btn--ghost">{t("login.submit.login")}</Link>
      </AuthCard>
    );
  }
  if (step.kind === "done") {
    return (
      <AuthCard title={t("invite.done.title")}>
        <Notice tone="green" title={t("invite.done", { county: step.county })}>
          {step.newAccount ? t("invite.done.new") : t("invite.done.old")}
        </Notice>
        <Link href={step.newAccount ? "/login" : "/"} className="btn btn--primary">{step.newAccount ? t("login.submit.login") : t("invite.open")} <ArrowRight size={16} aria-hidden /></Link>
      </AuthCard>
    );
  }

  const { invite, me } = step;
  const sub = t("invite.sub", { county: invite.county, email: invite.email, role: ROLE_LABELS[invite.role].toLowerCase() });
  if (invite.has_account) {
    const loginHref = `/login?next=${encodeURIComponent(`/accept-invite?token=${token}`)}`;
    if (!me) {
      return (
        <AuthCard title={t("invite.join")} sub={sub} error={error}>
          <Notice tone="blue" title={t("invite.has_account")}>{t("invite.has_account.text", { email: invite.email })}</Notice>
          <Link href={loginHref} className="btn btn--primary">{t("invite.login_first")} <ArrowRight size={16} aria-hidden /></Link>
        </AuthCard>
      );
    }
    if (me.email !== invite.email) {
      return (
        <AuthCard title={t("invite.join")} sub={sub} error={error}>
          <Notice tone="yellow" title={t("invite.logged_as", { email: me.email })}>{t("invite.wrong_account", { email: invite.email })}</Notice>
          <button className="btn btn--tertiary" onClick={logout}>{t("portal.logout")}</button>
        </AuthCard>
      );
    }
    return (
      <AuthCard title={t("invite.join")} sub={sub} error={error}>
        <form className="auth__form" onSubmit={submit}>
          <div className="form-actions auth__actions">
            <button className="btn btn--primary" disabled={busy}>{t("invite.accept")} <ArrowRight size={16} aria-hidden /></button>
          </div>
        </form>
      </AuthCard>
    );
  }
  return (
    <AuthCard title={t("invite.join")} sub={sub} error={error}>
      <form className="auth__form" onSubmit={submit}>
        <label className="field">
          <span className="field__label">{t("county.contact.email")}</span>
          <input className="input" type="email" value={invite.email} readOnly autoComplete="username" />
        </label>
        <label className="field">
          <span className="field__label">{t("login.name")}</span>
          <input className="input" required maxLength={200} autoFocus autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <label className="field">
          <span className="field__label">{t("invite.password")}</span>
          <input className="input" type="password" autoComplete="new-password" required minLength={12} value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
        <label className="field">
          <span className="field__label">{t("login.again")}</span>
          <input className="input" type="password" autoComplete="new-password" required minLength={12} value={again} onChange={(e) => setAgain(e.target.value)} />
        </label>
        <div className="form-actions auth__actions">
          <button className="btn btn--primary" disabled={busy}>{t("invite.create")} <ArrowRight size={16} aria-hidden /></button>
        </div>
      </form>
    </AuthCard>
  );
}

export default function AcceptInvite() {
  return <Suspense fallback={null}><Accept /></Suspense>;
}
