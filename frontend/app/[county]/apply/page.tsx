"use client";

import { ArrowLeft } from "@/components/icons";
import Link from "next/link";
import PermitList from "@/components/PermitList";
import { usePortal } from "@/components/PortalShell";
import { t } from "@/lib/i18n";

/** "New application": choose what you are applying for. */
export default function NewApplication() {
  const { slug, county, me } = usePortal();
  return (
    <div className="enter">
      <header className="band">
        <div className="band__in">
          <Link href={`/${slug}`} className="portal__back"><ArrowLeft size={16} aria-hidden /> {me ? t("applications.title") : county.branding.display_name || county.name}</Link>
          <h1 className="band__title">{t("permits.question")}</h1>
        </div>
      </header>
      <div className="portal portal--home">
        <PermitList slug={slug} />
      </div>
    </div>
  );
}
