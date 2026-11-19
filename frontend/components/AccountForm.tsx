"use client";

import { useState } from "react";
import { Notice, Skeleton } from "@/components/ui";
import { api } from "@/lib/api";
import { t } from "@/lib/i18n";
import { invalidate, useApi } from "@/lib/useApi";

const MIN_PASSWORD = 12;

/** A person's own account: the name shown to others and the password. The email is the login and is not editable here. Used by the staff workspace and the applicant portal. */
export default function AccountForm() {
  const me = useApi("me", api.me);
  const [name, setName] = useState<string | null>(null);
  const [nameState, setNameState] = useState<"idle" | "saving" | "saved" | "error">("idle");
  const [nameError, setNameError] = useState("");
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const [pwState, setPwState] = useState<"idle" | "saving" | "saved" | "error">("idle");
  const [pwError, setPwError] = useState("");

  if (!me.data) return <div style={{ display: "grid", gap: 12 }}><Skeleton h={24} w="30%" /><Skeleton h={120} /></div>;
  const shown = name ?? me.data.name;

  async function saveName(e: React.FormEvent) {
    e.preventDefault();
    setNameState("saving"); setNameError("");
    try { await api.updateMe(shown); invalidate("me"); await me.reload(); setName(null); setNameState("saved"); }
    catch (err) { setNameError((err as Error).message); setNameState("error"); }
  }
  async function savePassword(e: React.FormEvent) {
    e.preventDefault();
    setPwError("");
    if (next !== again) { setPwState("error"); setPwError(t("account.password.mismatch")); return; }
    setPwState("saving");
    try { await api.changePassword(current, next); setCurrent(""); setNext(""); setAgain(""); setPwState("saved"); }
    catch (err) { setPwError((err as Error).message); setPwState("error"); }
  }

  return (
    <div className="account">
      <section aria-labelledby="ac-name" className="account__card">
        <h2 id="ac-name" className="section__title">{t("account.name.title")}</h2>
        <form className="auth__form" onSubmit={saveName}>
          <label className="field">
            <span className="field__label">{t("account.email")}</span>
            <input className="input" value={me.data.email} disabled readOnly />
            <span className="field__helper">{t("account.email.help")}</span>
          </label>
          <label className="field">
            <span className="field__label">{t("login.name")}</span>
            <input className="input" autoComplete="name" required maxLength={120} value={shown} onChange={(e) => { setName(e.target.value); setNameState("idle"); }} />
          </label>
          {nameState === "error" && <Notice tone="red" title={t("account.failed")}>{nameError}</Notice>}
          {nameState === "saved" && <Notice tone="green" title={t("account.name.saved")} />}
          <div className="form-actions"><button className="btn btn--primary" disabled={nameState === "saving" || !shown.trim() || shown.trim() === me.data.name}>{t("account.save")}</button></div>
        </form>
      </section>

      <section aria-labelledby="ac-pw" className="account__card">
        <h2 id="ac-pw" className="section__title">{t("account.password.title")}</h2>
        <p className="helper">{t("account.password.help", { n: MIN_PASSWORD })}</p>
        <form className="auth__form" onSubmit={savePassword}>
          <label className="field">
            <span className="field__label">{t("account.password.current")}</span>
            <input className="input" type="password" autoComplete="current-password" required value={current} onChange={(e) => { setCurrent(e.target.value); setPwState("idle"); }} />
          </label>
          <label className="field">
            <span className="field__label">{t("account.password.new")}</span>
            <input className="input" type="password" autoComplete="new-password" required minLength={MIN_PASSWORD} value={next} onChange={(e) => { setNext(e.target.value); setPwState("idle"); }} />
          </label>
          <label className="field">
            <span className="field__label">{t("account.password.again")}</span>
            <input className="input" type="password" autoComplete="new-password" required value={again} onChange={(e) => { setAgain(e.target.value); setPwState("idle"); }} />
          </label>
          {pwState === "error" && <Notice tone="red" title={t("account.failed")}>{pwError}</Notice>}
          {pwState === "saved" && <Notice tone="green" title={t("account.password.saved")}>{t("account.password.saved.text")}</Notice>}
          <div className="form-actions"><button className="btn btn--primary" disabled={pwState === "saving" || !current || !next || !again}>{t("account.password.save")}</button></div>
        </form>
      </section>
    </div>
  );
}
