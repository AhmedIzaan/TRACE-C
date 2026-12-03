"use client";

import { ArrowRight } from "@/components/icons";
import Link from "next/link";
import { CountyBadge } from "@/components/brand/Mark";
import PortalDashboard from "@/components/portal/PortalDashboard";
import PermitList from "@/components/PermitList";
import { usePortal } from "@/components/PortalShell";
import { Skeleton } from "@/components/ui";
import { api } from "@/lib/api";
import { t } from "@/lib/i18n";

/** A county's home (T3.1). Signed out: a short service page (whose it is, what can be applied for, how it goes). Signed in: the person's dashboard. The permit checklists live on
 * each permit's own page. */
export default function County() {
  const { slug, county, me } = usePortal();
  const b = county.branding;
  const name = b.display_name || county.name;
  if (me === undefined) return <div className="portal portal--home" aria-busy="true"><Skeleton w="50%" h={40} /><Skeleton h={120} /></div>;
  if (me) return <PortalDashboard slug={slug} userId={me.id} />;

  return (
    <div className="countyhome enter">
      <header className="countyhome__head">
        <div className="countyhome__in">
          <CountyBadge name={name} src={b.logo ? api.publicLogoUrl(slug, b.logo) : null} size={64} />
          <div>
            <h1 className="countyhome__title">{name}</h1>
            <p className="countyhome__lead">{t("county.intro")}</p>
          </div>
          <Link href={`/${slug}/login`} className="btn btn--tertiary countyhome__track">{t("county.track")} <ArrowRight size={16} aria-hidden /></Link>
        </div>
      </header>
      <div className="countyhome__body">
        <section aria-labelledby="apply-title" className="homesec">
          <h2 id="apply-title" className="countyhome__h">{t("permits.question")}</h2>
          <PermitList slug={slug} level="h3" />
        </section>
        <section aria-labelledby="how-title" className="homesec">
          <h2 id="how-title" className="countyhome__h">{t("how.title")}</h2>
          <ol className="how">
            {([1, 2, 3, 4] as const).map((n) => (
              <li key={n} className="how__step">
                <span className="how__n" aria-hidden>{n}</span>
                <h3 className="how__name">{t(`how.${n}.title`)}</h3>
                <p className="how__text">{t(`how.${n}.text`)}</p>
              </li>
            ))}
          </ol>
        </section>
      </div>
    </div>
  );
}
