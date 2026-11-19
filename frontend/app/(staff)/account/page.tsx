"use client";

import AccountForm from "@/components/AccountForm";
import { PageHead } from "@/components/ui";
import { t } from "@/lib/i18n";

/** The staff member's own account (T16.5). */
export default function Account() {
  return (
    <div className="page" style={{ maxWidth: 720, margin: "0 auto" }}>
      <PageHead title={t("account.title")} sub={t("account.sub")} />
      <AccountForm />
    </div>
  );
}
