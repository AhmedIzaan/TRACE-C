"use client";

import { ArrowRight, CheckmarkFilled, CircleDash } from "@/components/icons";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import Illustration from "@/components/brand/Illustration";
import { useDemoAccounts } from "@/components/DemoLogin";
import { CountyBadge } from "@/components/brand/Mark";
import PasswordField from "@/components/PasswordField";
import { usePortal } from "@/components/PortalShell";
import { Notice } from "@/components/ui";
import { api, safeNext } from "@/lib/api";
import { landingAfterLogin } from "@/lib/landing";
import { t } from "@/lib/i18n";
import { useApi } from "@/lib/useApi";

type Mode = "login" | "signup" | "forgot";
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

/** A county's sign in, create account and forgot password, each at its own address (`?mode=`), so Back works. The county is the host: its badge, what an account is for here and how to
 * reach it sit beside the form. After signing in a person lands where they were going (`next`), else on their applications. */
function Form() {
  const { slug, county, me } = usePortal();
  const params = useSearchParams();
  const asked = params.get("next");
  const next = safeNext(asked, `/${slug}`);
  const raw = params.get("mode");
  const mode: Mode = raw === "signup" || raw === "forgot" ? raw : "login";
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [again, setAgain] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState<"signup" | "forgot" | null>(null);
  useEffect(() => { setError(""); setPassword(""); setAgain(""); setSent(null); }, [mode]);
  // With demo logins on (T10.8) there is one sign-in page, the demo accounts: go there, keeping where the visitor was going.
  const demo = useDemoAccounts();
  const toDemo = !me && !!demo?.accounts.length;
  useEffect(() => { if (toDemo) window.location.replace(`/login?next=${encodeURIComponent(next)}`); }, [toDemo, next]);

  const b = county.branding;
  const countyName = b.display_name || county.name;
  // Sent here on the way to a permit: say which one.
  const permitKey = asked?.match(new RegExp(`^/${slug}/apply/([^/?]+)`))?.[1];
  const types = useApi(permitKey ? `public-types:${slug}` : null, () => api.publicPermitTypes(slug));
  const permit = types.data?.find((p) => p.key === permitKey)?.name;
  const href = (to: Mode) => {
    const q = new URLSearchParams();
    if (to !== "login") q.set("mode", to);
    if (asked) q.set("next", next);
    return `/${slug}/login${q.size ? `?${q}` : ""}`;
  };

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setError("");
    if (mode === "signup" && password !== again) return setError(t("login.mismatch"));
    setBusy(true);
    try {
      if (mode === "forgot") {
        await api.forgotPassword(email, slug);
        setSent("forgot");
      } else if (mode === "signup") {
        await api.signup(email, name, password, slug);
        setPassword(""); setAgain("");
        setSent("signup");
      } else {
        const user = await api.login(email, password);
        // A full load, so nothing of the previous user stays in memory. A platform root also enters a code first (T1.8).
        // Staff who used the applicants' door still arrive at their work; an explicit `next` is always followed.
        const target = asked ? next : await landingAfterLogin(slug, next);
        window.location.assign(user.mfa === "required" || user.mfa === "setup_required" ? `/mfa?next=${encodeURIComponent(target)}` : target);
        return;
      }
    } catch (e) {
      setError((e as Error).message);
    }
    setBusy(false);
  }

  if (!me && (demo === null || toDemo)) return null;
  let card: React.ReactNode;
  if (me) {
    card = (
      <>
        <div className="authc__head"><h1>{t("login.in.title")}</h1><p className="authc__sub">{t("login.in.as", { name: me.name })} · {me.email}</p></div>
        <a className="btn btn--primary signin__wide" href={next}>{t("applications.continue")} <ArrowRight size={16} aria-hidden /></a>
        <p className="signin__alt"><button type="button" className="link-btn" onClick={async () => { await api.logout().catch(() => {}); window.location.reload(); }}>{t("login.in.other")}</button></p>
      </>
    );
  } else if (sent) {
    const signup = sent === "signup";
    card = (
      <>
        <Illustration scene="done" width={112} className="authc__scene" />
        <div className="authc__head" role="status">
          <h1>{t("login.mail.title")}</h1>
          <p className="authc__sub">{signup ? t("login.signed_up.title", { email: email.trim().toLowerCase() }) : t("login.reset_sent.title")}</p>
        </div>
        <p>{signup ? t("login.signed_up.text") : t("login.reset_sent.text")}</p>
        <Link href={href("login")} onClick={() => setSent(null)} className="btn btn--primary signin__wide">{signup ? t("login.submit.login") : t("login.back")} <ArrowRight size={16} aria-hidden /></Link>
      </>
    );
  } else {
    const title = mode === "signup" ? t("signup.title") : mode === "forgot" ? t("login.forgot.title") : t("login.submit.login");
    const sub = mode === "forgot" ? t("login.forgot.sub") : permit ? t(mode === "signup" ? "signup.apply" : "signin.apply", { permit }) : t(mode === "signup" ? "signup.sub" : "signin.sub");
    card = (
      <>
        <div className="authc__head"><h1>{title}</h1><p className="authc__sub">{sub}</p></div>
        {error && <Notice tone="red" title={error} />}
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
          {mode !== "forgot" && (
            <PasswordField label={t("login.password")} value={password} onChange={setPassword} autoComplete={mode === "signup" ? "new-password" : "current-password"}
              minLength={mode === "signup" ? MIN_PASSWORD : undefined} aside={mode === "login" ? <Link href={href("forgot")} className="field__aside">{t("login.forgot")}</Link> : undefined} />
          )}
          {mode === "signup" && (
            <>
              <PasswordField label={t("login.again")} value={again} onChange={setAgain} autoComplete="new-password" />
              <Rules password={password} again={again} />
            </>
          )}
          <button className="btn btn--primary signin__wide" disabled={busy}>
            {mode === "forgot" ? t("login.submit.forgot") : mode === "signup" ? t("login.submit.signup") : t("login.submit.login")} <ArrowRight size={16} aria-hidden />
          </button>
          {mode === "signup" && <p className="helper">{t("login.signup.note")}</p>}
        </form>
        <p className="signin__alt">
          {mode === "login" && <>{t("signin.new")} <Link href={href("signup")}>{t("login.submit.signup")}</Link></>}
          {mode === "signup" && <>{t("signup.have")} <Link href={href("login")}>{t("login.submit.login")}</Link></>}
          {mode === "forgot" && <Link href={href("login")}>{t("login.back")}</Link>}
        </p>
      </>
    );
  }

  return (
    <div className="signin">
      <div className="signin__form">
        <div className="auth signin__card enter">
          {card}
          {!me && <p className="signin__staff">{t("signin.staff")} <Link href="/login">{t("portal.staff.signin")}</Link></p>}
        </div>
      </div>
      <aside className="signin__county" aria-labelledby="signin-county">
        <CountyBadge name={countyName} src={b.logo ? api.publicLogoUrl(slug, b.logo) : null} size={64} />
        <div>
          <h2 id="signin-county" className="signin__name">{countyName}</h2>
          <p className="signin__kind">{t("signin.portal")}</p>
        </div>
        <ul className="signin__does">
          <li>{t("signin.does.apply")}</li>
          <li>{t("signin.does.follow")}</li>
          <li>{t("signin.does.answer")}</li>
        </ul>
        {(b.contact_email || b.contact_phone) && (
          <div className="signin__help">
            <p>{t("signin.help")}</p>
            {b.contact_email && <a href={`mailto:${b.contact_email}`}>{b.contact_email}</a>}
            {b.contact_phone && <a href={`tel:${b.contact_phone.replace(/[^+\d]/g, "")}`}>{b.contact_phone}</a>}
          </div>
        )}
        <Link href={`/${slug}`} className="signin__browse">{t("signin.browse")}</Link>
      </aside>
    </div>
  );
}

export default function PortalLogin() {
  return <Suspense fallback={null}><Form /></Suspense>;
}
