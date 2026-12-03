"use client";

import AccountForm from "@/components/AccountForm";
import { DashHead } from "@/components/Dash";
import { useRequireLogin } from "@/components/PortalShell";
import { Skeleton } from "@/components/ui";
import { t } from "@/lib/i18n";

/** The applicant's own account (T16.5): name and password. */
export default function Account() {
  const me = useRequireLogin();
  if (!me) return <div className="dash dash--narrow"><Skeleton w="50%" h={32} /><Skeleton h={160} /></div>;
  return (
    <div className="dash enter">
      <DashHead title={t("account.title")} sub={t("account.sub")} />
      <div className="account-panels"><AccountForm /></div>
    </div>
  );
}
