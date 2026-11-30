"use client";

import { ArrowLeft } from "@/components/icons";
import Link from "next/link";
import AccountForm from "@/components/AccountForm";
import { usePortal, useRequireLogin } from "@/components/PortalShell";
import { Skeleton } from "@/components/ui";
import { t } from "@/lib/i18n";

/** The applicant's own account (T16.5): name and password. */
export default function Account() {
  const { slug } = usePortal();
  const me = useRequireLogin();
  if (!me) return <div className="portal portal--narrow"><Skeleton w="50%" h={32} /><Skeleton h={160} /></div>;
  return (
    <div className="portal portal--narrow">
      <Link href={`/${slug}`} className="back"><ArrowLeft size={16} aria-hidden /> {t("account.back")}</Link>
      <h1 className="page-title">{t("account.title")}</h1>
      <p className="page-sub">{t("account.sub")}</p>
      <AccountForm />
    </div>
  );
}
