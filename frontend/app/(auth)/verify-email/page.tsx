"use client";

import { ArrowRight } from "@carbon/icons-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import AuthCard from "@/components/AuthCard";
import { Notice } from "@/components/ui";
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

  return (
    <AuthCard title={t("verify.title")}>
      {state.status === "working" && <p className="helper">{t("verify.checking")}</p>}
      {state.status === "ok" && <Notice tone="green" title={t("verify.ok")} />}
      {state.status === "failed" && <Notice tone="red" title={state.message ?? t("verify.invalid")}>{t("verify.again")}</Notice>}
      {state.status !== "working" && <Link href={login} className="btn btn--primary">{t("login.submit.login")} <ArrowRight size={16} aria-hidden /></Link>}
    </AuthCard>
  );
}

export default function VerifyEmail() {
  return <Suspense fallback={null}><Verify /></Suspense>;
}
