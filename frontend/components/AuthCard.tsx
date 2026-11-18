import type { ReactNode } from "react";
import { Notice } from "./ui";

/** The frame of the login, reset-password and verify-email pages. */
export default function AuthCard({ title, sub, error, children }: { title: string; sub?: string; error?: string; children?: ReactNode }) {
  return (
    <div className="auth enter">
      <h1>{title}</h1>
      {sub && <p className="helper">{sub}</p>}
      {error && <Notice tone="red" title={error} />}
      {children}
    </div>
  );
}
