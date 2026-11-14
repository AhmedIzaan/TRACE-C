"use client";

import { ArrowRight } from "@carbon/icons-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import AuthCard from "@/components/AuthCard";
import { Notice } from "@/components/ui";
import { api, loginHref } from "@/lib/api";

function Verify() {
  const params = useSearchParams();
  const token = params.get("token") ?? "";
  const login = loginHref(params.get("county"));
  const [state, setState] = useState<{ status: "working" | "ok" | "failed"; message?: string }>(
    token ? { status: "working" } : { status: "failed", message: "This link has no token." });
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
    <AuthCard title="Verify your email">
      {state.status === "working" && <p className="helper">Checking the link...</p>}
      {state.status === "ok" && <Notice tone="green" title="Your email is verified." />}
      {state.status === "failed" && <Notice tone="red" title={state.message ?? "This link is invalid or has expired."}>Log in to ask for a new one.</Notice>}
      {state.status !== "working" && <Link href={login} className="btn btn--primary">Log in <ArrowRight size={16} aria-hidden /></Link>}
    </AuthCard>
  );
}

export default function VerifyEmail() {
  return <Suspense fallback={null}><Verify /></Suspense>;
}
