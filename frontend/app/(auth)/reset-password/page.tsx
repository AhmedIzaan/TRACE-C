"use client";

import { ArrowRight } from "@carbon/icons-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import AuthCard from "@/components/AuthCard";
import { Notice } from "@/components/ui";
import { api, loginHref } from "@/lib/api";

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
    if (password !== again) return setError("The two passwords are not the same.");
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
      <AuthCard title="Reset your password">
        <Notice tone="red" title="This link has no token.">Open the link from the email again, or ask for a new one.</Notice>
        <Link href={login} className="btn btn--ghost">Log in</Link>
      </AuthCard>
    );
  }
  if (done) {
    return (
      <AuthCard title="Password changed">
        <Notice tone="green" title="Your password is changed.">You were logged out everywhere. Log in with the new one.</Notice>
        <Link href={login} className="btn btn--primary">Log in <ArrowRight size={16} aria-hidden /></Link>
      </AuthCard>
    );
  }
  return (
    <AuthCard title="Choose a new password" sub="At least 12 characters." error={error}>
      <form className="auth__form" onSubmit={submit}>
        <label className="field">
          <span className="field__label">New password</span>
          <input className="input" type="password" autoComplete="new-password" required minLength={12} autoFocus value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
        <label className="field">
          <span className="field__label">New password again</span>
          <input className="input" type="password" autoComplete="new-password" required minLength={12} value={again} onChange={(e) => setAgain(e.target.value)} />
        </label>
        <div className="form-actions auth__actions">
          <button className="btn btn--primary" disabled={busy}>Change password <ArrowRight size={16} aria-hidden /></button>
        </div>
      </form>
    </AuthCard>
  );
}

export default function ResetPassword() {
  return <Suspense fallback={null}><ResetForm /></Suspense>;
}
