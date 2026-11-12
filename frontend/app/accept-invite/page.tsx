"use client";

import { ArrowRight } from "@carbon/icons-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import AuthCard from "@/components/AuthCard";
import { Notice } from "@/components/ui";
import { api, ROLE_LABELS, type InvitePreview, type Me } from "@/lib/api";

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
    if (!token) { setStep({ kind: "invalid", message: "This link has no invitation in it." }); return; }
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
    if (!step.invite.has_account && password !== again) return setError("The two passwords are not the same.");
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

  if (step.kind === "loading") return <AuthCard title="Invitation" sub="Checking the link..." />;
  if (step.kind === "invalid") {
    return (
      <AuthCard title="Invitation">
        <Notice tone="red" title={step.message} />
        <Link href="/login" className="btn btn--ghost">Log in</Link>
      </AuthCard>
    );
  }
  if (step.kind === "done") {
    return (
      <AuthCard title="You are in">
        <Notice tone="green" title={`You joined ${step.county}.`}>
          {step.newAccount ? "Your account is ready. Log in with your email and the password you chose." : "The county is now available in your account."}
        </Notice>
        <Link href={step.newAccount ? "/login" : "/"} className="btn btn--primary">{step.newAccount ? "Log in" : "Open Plan Review"} <ArrowRight size={16} aria-hidden /></Link>
      </AuthCard>
    );
  }

  const { invite, me } = step;
  const sub = `${invite.county} invites ${invite.email} as ${ROLE_LABELS[invite.role].toLowerCase()}.`;
  if (invite.has_account) {
    const loginHref = `/login?next=${encodeURIComponent(`/accept-invite?token=${token}`)}`;
    if (!me) {
      return (
        <AuthCard title="Join a county" sub={sub} error={error}>
          <Notice tone="blue" title="You already have an account.">Log in as {invite.email}, then come back to this page to accept.</Notice>
          <Link href={loginHref} className="btn btn--primary">Log in first <ArrowRight size={16} aria-hidden /></Link>
        </AuthCard>
      );
    }
    if (me.email !== invite.email) {
      return (
        <AuthCard title="Join a county" sub={sub} error={error}>
          <Notice tone="yellow" title={`You are logged in as ${me.email}.`}>This invitation is for {invite.email}. Log out and log in as that account.</Notice>
          <button className="btn btn--tertiary" onClick={logout}>Log out</button>
        </AuthCard>
      );
    }
    return (
      <AuthCard title="Join a county" sub={sub} error={error}>
        <form className="auth__form" onSubmit={submit}>
          <div className="form-actions auth__actions">
            <button className="btn btn--primary" disabled={busy}>Accept invitation <ArrowRight size={16} aria-hidden /></button>
          </div>
        </form>
      </AuthCard>
    );
  }
  return (
    <AuthCard title="Join a county" sub={sub} error={error}>
      <form className="auth__form" onSubmit={submit}>
        <label className="field">
          <span className="field__label">Email</span>
          <input className="input" type="email" value={invite.email} readOnly autoComplete="username" />
        </label>
        <label className="field">
          <span className="field__label">Your name</span>
          <input className="input" required maxLength={200} autoFocus autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <label className="field">
          <span className="field__label">Password (at least 12 characters)</span>
          <input className="input" type="password" autoComplete="new-password" required minLength={12} value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
        <label className="field">
          <span className="field__label">Password again</span>
          <input className="input" type="password" autoComplete="new-password" required minLength={12} value={again} onChange={(e) => setAgain(e.target.value)} />
        </label>
        <div className="form-actions auth__actions">
          <button className="btn btn--primary" disabled={busy}>Create account and join <ArrowRight size={16} aria-hidden /></button>
        </div>
      </form>
    </AuthCard>
  );
}

export default function AcceptInvite() {
  return <Suspense fallback={null}><Accept /></Suspense>;
}
