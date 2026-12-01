"use client";

import { ArrowRight } from "@/components/icons";
import { Suspense, useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import AuthCard from "@/components/AuthCard";
import { Notice } from "@/components/ui";
import { api, type Me, type MfaSetup } from "@/lib/api";

/** Only paths of this site are followed after the code. */
const safeNext = (next: string | null) => (next && next.startsWith("/") && !next.startsWith("//") ? next : "/platform");

/** The second step of a platform root's login (T1.8): enter the code from the authenticator app (or a recovery code), or enrol first. */
function Mfa() {
  const next = safeNext(useSearchParams().get("next"));
  const [me, setMe] = useState<Me | null>(null);
  const [setup, setSetup] = useState<MfaSetup | null>(null);
  const [recovery, setRecovery] = useState<string[] | null>(null);
  const [useRecovery, setUseRecovery] = useState(false);
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const started = useRef(false);

  const go = () => window.location.assign(next);
  // What was last copied, so the button can say so; a browser that refuses the clipboard leaves the text to select by hand.
  const [copied, setCopied] = useState("");
  const copy = (what: string, text: string) => navigator.clipboard?.writeText(text).then(() => setCopied(what), () => setError("The browser did not allow copying. Select the text instead."));

  useEffect(() => {
    if (started.current) return;       // one secret per visit: setup replaces the previous one (React strict mode runs effects twice)
    started.current = true;
    api.me().then(async (user) => {
      setMe(user);
      if (user.mfa === "ok" || user.mfa === "none") { go(); return; }
      if (user.mfa === "setup_required") {
        try { setSetup(await api.mfaSetup()); } catch (e) { setError((e as Error).message); }
      }
    }, (e: Error) => setError(e.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      if (me?.mfa === "setup_required") {
        setRecovery((await api.mfaConfirm(code)).recovery_codes);
        setBusy(false);
        return;
      }
      await api.mfaVerify(useRecovery ? { recovery_code: code } : { code });
      go();
      return;
    } catch (e) {
      setError((e as Error).message);
    }
    setBusy(false);
  }

  if (recovery) {
    return (
      <AuthCard title="Save your recovery codes" sub="Two-factor sign-in is on. Each code works once if you lose your authenticator app.">
        <Notice tone="yellow" title="These are shown only now.">Store them somewhere safe, apart from your password.</Notice>
        <ul className="codes" aria-label="Recovery codes">
          {recovery.map((c) => <li key={c}>{c}</li>)}
        </ul>
        <button type="button" className="link-btn codes__copy" onClick={() => copy("codes", recovery.join("\n"))} aria-live="polite">{copied === "codes" ? "Copied" : "Copy all the codes"}</button>
        <div className="form-actions auth__actions">
          <button className="btn btn--primary" onClick={go}>I saved them, continue <ArrowRight size={16} aria-hidden /></button>
        </div>
      </AuthCard>
    );
  }

  if (me?.mfa === "setup_required") {
    return (
      <AuthCard title="Set up two-factor sign-in" sub="Platform accounts need a code from an authenticator app at every login." error={error}>
        {setup && (
          <form className="auth__form" onSubmit={submit}>
            <div className="field">
              <span className="field__label">1. Add this account to your authenticator app</span>
              <span className="secret" aria-label="Secret key">{setup.secret.match(/.{1,4}/g)?.join(" ")}</span>
              <button type="button" className="link-btn codes__copy" onClick={() => copy("key", setup.secret)} aria-live="polite">{copied === "key" ? "Copied" : "Copy the key"}</button>
              <span className="helper">Choose &quot;enter a setup key&quot; (time based). On a phone, <a href={setup.otpauth_uri}>open it in the app</a>. If you reload this page a new key is made: remove the old entry.</span>
            </div>
            <label className="field">
              <span className="field__label">2. Enter the 6-digit code it shows</span>
              <input className="input mono" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9 ]{6,7}" required autoFocus value={code} onChange={(e) => setCode(e.target.value)} />
            </label>
            <div className="form-actions auth__actions">
              <button className="btn btn--primary" disabled={busy}>Turn on <ArrowRight size={16} aria-hidden /></button>
            </div>
          </form>
        )}
      </AuthCard>
    );
  }

  return (
    <AuthCard title="Enter your code" sub={useRecovery ? "Use one of your recovery codes. Each works once." : "Open your authenticator app and enter the 6-digit code."} error={error}>
      {me?.mfa === "required" && (
        <form className="auth__form" onSubmit={submit}>
          <label className="field">
            <span className="field__label">{useRecovery ? "Recovery code" : "Code"}</span>
            <input className="input mono" inputMode={useRecovery ? "text" : "numeric"} autoComplete="one-time-code" required autoFocus value={code}
              pattern={useRecovery ? "[0-9a-fA-F\\- ]{16,19}" : "[0-9 ]{6,7}"} onChange={(e) => setCode(e.target.value)} />
          </label>
          <div className="form-actions auth__actions">
            <button className="btn btn--primary" disabled={busy}>Continue <ArrowRight size={16} aria-hidden /></button>
            <button type="button" className="btn btn--ghost" onClick={() => { setError(""); setCode(""); setUseRecovery(!useRecovery); }}>
              {useRecovery ? "Use the app instead" : "Use a recovery code"}
            </button>
          </div>
        </form>
      )}
    </AuthCard>
  );
}

export default function MfaPage() {
  return <Suspense fallback={null}><Mfa /></Suspense>;
}
