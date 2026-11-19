"use client";

import { ArrowLeft } from "@carbon/icons-react";
import Link from "next/link";
import AccountForm from "@/components/AccountForm";
import { usePortal } from "@/components/PortalShell";
import { Empty } from "@/components/ui";
import { t } from "@/lib/i18n";

/** The applicant's own account (T16.5): name and password. */
export default function Account() {
  const { slug, me } = usePortal();
  if (!me) return <div className="portal portal--narrow"><Empty scene="sheets" title={t("applications.login")} action={<Link className="btn btn--primary" href={`/${slug}/login?next=/${slug}/account`}>{t("login.submit.login")}</Link>}>{t("account.login.text")}</Empty></div>;
  return (
    <div className="portal portal--narrow">
      <Link href={`/${slug}`} className="back"><ArrowLeft size={16} aria-hidden /> {t("account.back")}</Link>
      <h1 className="page-title">{t("account.title")}</h1>
      <p className="page-sub">{t("account.sub")}</p>
      <AccountForm />
    </div>
  );
}
