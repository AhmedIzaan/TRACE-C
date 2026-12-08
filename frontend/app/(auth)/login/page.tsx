"use client";

import { ArrowRight } from "@/components/icons";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import AuthCard from "@/components/AuthCard";
import DemoLogin, { useDemoAccounts } from "@/components/DemoLogin";
import PasswordField from "@/components/PasswordField";
import { api, safeNext } from "@/lib/api";
import { landingAfterLogin } from "@/lib/landing";
import { t } from "@/lib/i18n";

/** Sign in. With demo logins on (T10.8) the page is only the demo accounts, one button each; otherwise staff sign in, and "forgot password"
 *  at `?mode=forgot`. */
function LoginForm() {
  const params = useSearchParams();
  const next = params.get("next");
  const forgot = params.get("mode") === "forgot";
  const [sent, setSent] = useState(false);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const demo = useDemoAccounts();
  useEffect(() => { setError(""); setPassword(""); setSent(false); }, [forgot]);
  const href = (toForgot: boolean) => {
    const q = new URLSearchParams();
    if (toForgot) q.set("mode", "forgot");
    if (next) q.set("next", next);
    return `/login${q.size ? `?${q}` : ""}`;
  };

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      if (forgot) {
        await api.forgotPassword(email);
        setSent(true);
      } else {
        const me = await api.login(email, password);
        // A full load, so nothing of the previous user stays in memory. Only paths of this site are followed.
        const target = safeNext(next, me.is_platform_root ? "/platform" : await landingAfterLogin(null, "/"));
        // A platform root also enters a code (or enrols) before anything else opens (T1.8).
        window.location.assign(me.mfa === "required" || me.mfa === "setup_required" ? `/mfa?next=${encodeURIComponent(target)}` : target);
        return;
      }
    } catch (e) {
      setError((e as Error).message);
    }
    setBusy(false);
  }

  if (demo === null) return null;              // a moment, while the server says whether this is the demo
  if (demo.accounts.length) {
    return (
      <AuthCard title={t("demo.title")} sub={t("demo.sub")}>
        <DemoLogin found={demo} next={next} />
      </AuthCard>
    );
  }
  if (forgot && sent) {
    return (
      <AuthCard scene="done" title={t("login.mail.title")} sub={t("login.reset_sent.title")}>
        <p>{t("login.reset_sent.text")}</p>
        <Link href={href(false)} className="btn btn--primary signin__wide">{t("login.back")} <ArrowRight size={16} aria-hidden /></Link>
      </AuthCard>
    );
  }
  return (
    <AuthCard title={forgot ? t("login.forgot.title") : t("staff.login.title")} sub={forgot ? t("login.forgot.sub") : t("staff.login.sub")} error={error}
      foot={<p>{t("login.applicant_hint")}</p>}>
      <form className="auth__form" onSubmit={submit} key={forgot ? "forgot" : "login"}>
        <label className="field">
          <span className="field__label">{t("county.contact.email")}</span>
          <input className="input" type="email" autoComplete="username" required autoFocus value={email} onChange={(e) => setEmail(e.target.value)} />
        </label>
        {!forgot && (
          <PasswordField label={t("login.password")} value={password} onChange={setPassword} autoComplete="current-password"
            aside={<Link href={href(true)} className="field__aside">{t("login.forgot")}</Link>} />
        )}
        <button className="btn btn--primary signin__wide" disabled={busy}>{forgot ? t("login.submit.forgot") : t("login.submit.login")} <ArrowRight size={16} aria-hidden /></button>
      </form>
      {forgot && <p className="signin__alt"><Link href={href(false)}>{t("login.back")}</Link></p>}
    </AuthCard>
  );
}

export default function Login() {
  return <Suspense fallback={null}><LoginForm /></Suspense>;
}
