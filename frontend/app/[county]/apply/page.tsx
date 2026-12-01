"use client";

import { ArrowLeft } from "@/components/icons";
import Link from "next/link";
import { DashHead, Panel } from "@/components/Dash";
import PermitList from "@/components/PermitList";
import { usePortal } from "@/components/PortalShell";
import { t } from "@/lib/i18n";

/** "New application": choose what you are applying for. Signed in it is a dashboard screen; signed out, a public page under the county's band. */
export default function NewApplication() {
  const { slug, county, me } = usePortal();
  if (me) {
    return (
      <div className="dash enter">
        <DashHead title={t("home.new")} sub={t("permits.question")} />
        <div className="dgrid">
          <div className="dgrid__main"><Panel title={t("county.types.what.title")}><PermitList slug={slug} level="h3" /></Panel></div>
          <div className="dgrid__side">
            <Panel title={t("how.title")}>
              <ol className="howlist">{([1, 2, 3, 4] as const).map((n) => <li key={n}><strong>{t(`how.${n}.title`)}</strong><span>{t(`how.${n}.text`)}</span></li>)}</ol>
            </Panel>
          </div>
        </div>
      </div>
    );
  }
  return (
    <div className="enter">
      <header className="band">
        <div className="band__in">
          <Link href={`/${slug}`} className="portal__back"><ArrowLeft size={16} aria-hidden /> {county.branding.display_name || county.name}</Link>
          <h1 className="band__title">{t("permits.question")}</h1>
        </div>
      </header>
      <div className="portal portal--home">
        <PermitList slug={slug} />
      </div>
    </div>
  );
}
