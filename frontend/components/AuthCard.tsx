import type { ReactNode } from "react";
import { t } from "@/lib/i18n";
import Illustration from "./brand/Illustration";
import { Mark } from "./brand/Mark";
import { Notice } from "./ui";

/** The frame of the login, reset-password and verify-email pages: the form, and beside it (on wide screens) the idea of the product drawn once: a finding traced to a box on a sheet.
 * The mark draws itself as the page arrives; that and the trace are the only motion. */
export default function AuthCard({ title, sub, error, children }: { title: string; sub?: string; error?: string; children?: ReactNode }) {
  return (
    <div className="auth-shell">
      <div className="auth enter">
        <Mark size={40} draw />
        <h1>{title}</h1>
        {sub && <p className="helper">{sub}</p>}
        {error && <Notice tone="red" title={error} />}
        {children}
      </div>
      <aside className="auth-art" aria-hidden>
        <Illustration scene="trace" width="min(100%, 540px)" animate />
        <p className="auth-art__line">{t("brand.line")}</p>
      </aside>
    </div>
  );
}
