"use client";

import { ArrowRight } from "@/components/icons";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import AuthCard from "@/components/AuthCard";
import { api, loginHref } from "@/lib/api";
import { t } from "@/lib/i18n";

function Verify() {
  const params = useSearchParams();
  const token = params.get("token") ?? "";
  const login = loginHref(params.get("county"));
  const [state, setState] = useState<{ status: "working" | "ok" | "failed"; message?: string }>(
    token ? { status: "working" } : { status: "failed", message: t("auth.no_token") });
  const started = useRef(false);

  useEffect(() => {
    if (!token || started.current) return;     // the token works once: do not send it twice (React strict mode runs effects twice)
    started.current = true;
    api.verifyEmail(token).then(
      () => setState({ status: "ok" }),
      (e: Error) => setState({ status: "failed", message: e.message }),
    );
  }, [token]);

  if (state.status === "working") return <AuthCard title={t("verify.title")} sub={t("verify.checking")} />;
  const ok = state.status === "ok";
  return (
    <AuthCard scene={ok ? "done" : "error"} title={ok ? t("verify.ok.title") : t("auth.broken.title")}
      sub={ok ? t("verify.ok.text") : `${state.message ?? t("verify.invalid")} ${t("verify.again")}`}>
      <Link href={login} className="btn btn--primary signin__wide">{t("login.submit.login")} <ArrowRight size={16} aria-hidden /></Link>
    </AuthCard>
  );
}

export default function VerifyEmail() {
  return <Suspense fallback={null}><Verify /></Suspense>;
}
