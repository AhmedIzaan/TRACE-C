"use client";

import { ArrowLeft, ArrowRight } from "@carbon/icons-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import Needs from "@/components/Needs";
import { usePortal } from "@/components/PortalShell";
import { Empty, LoadError, Notice, Skeleton } from "@/components/ui";
import { api } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import { t } from "@/lib/i18n";
import { useApi } from "@/lib/useApi";

/** Where "Start application" leads (T3.1-T3.3). Not signed in: to the county's login and back. Signed in: if there are drafts of this permit
 * type here, offer to continue one (so a second click does not make a second draft); otherwise start a draft and open the form. */
export default function Apply() {
  const { permitType } = useParams<{ permitType: string }>();
  const { slug, county, me } = usePortal();
  const router = useRouter();
  const type = useApi(`public-type:${slug}:${permitType}`, () => api.publicPermitType(slug, permitType));
  const mine = useApi(me ? `my-applications:${me.id}` : null, () => api.myApplications());
  const [starting, setStarting] = useState(false);
  const [failed, setFailed] = useState("");
  const here = `/${slug}/apply/${permitType}`;
  const drafts = (mine.data ?? []).filter((a) => a.state === "draft" && a.county.slug === slug && a.permit_type === type.data?.name);

  useEffect(() => {
    if (me === null) router.replace(`/${slug}/login?next=${encodeURIComponent(here)}`);
  }, [me, router, slug, here]);

  async function start() {
    setStarting(true);
    setFailed("");
    try {
      const draft = await api.startApplication(slug, permitType);
      router.replace(`/${slug}/applications/${draft.id}/edit`);
    } catch (e) {
      setFailed((e as Error).message);
      setStarting(false);
    }
  }

  // No drafts of this type: start one straight away.
  const ready = !!type.data && !!mine.data;
  useEffect(() => {
    if (ready && drafts.length === 0 && !starting && !failed) start();
  }, [ready]); // eslint-disable-line react-hooks/exhaustive-deps

  const closed = !type.data && /not found/i.test(type.error ?? "");
  if (!me || (!closed && !type.error && !mine.error && (!ready || drafts.length === 0) && !failed)) {
    return (
      <div className="portal portal--narrow" aria-busy="true">
        <Skeleton w="50%" h={32} />
        <Skeleton w="70%" h={14} />
        <p className="helper">{t("apply.opening")}</p>
      </div>
    );
  }
  return (
    <div className="portal portal--narrow enter">
      <Link href={`/${slug}`} className="portal__back"><ArrowLeft size={16} aria-hidden /> {county.branding.display_name || county.name}</Link>
      {closed ? (
        <Empty scene="error" title={t("apply.closed.title")}>{t("apply.closed.text")}</Empty>
      ) : (
        <>
          <h1 className="page-title">{type.data ? t("apply.title", { name: type.data.name }) : t("apply.title.none")}</h1>
          {type.error && !type.data && <LoadError what={t("apply.what.type")} message={type.error} onRetry={type.reload} />}
          {mine.error && !mine.data && <LoadError what={t("applications.error.what")} message={mine.error} onRetry={mine.reload} />}
          {failed && <Notice tone="red" title={t("apply.failed")}>{failed}</Notice>}
          {drafts.length > 0 && (
            <section aria-labelledby="drafts-title" className="resume">
              <h2 id="drafts-title" className="section__title">{drafts.length === 1 ? t("apply.drafts.one") : t("apply.drafts.many")}</h2>
              <ul className="applist">
                {drafts.map((d) => (
                  <li key={d.id} className="applist__item">
                    <div className="applist__text">
                      <span className="applist__name">{d.name}</span>
                      <span className="helper">{t("apply.last_saved", { when: fmtDateTime(d.updated_at ?? d.created_at) })}</span>
                    </div>
                    <Link href={`/${slug}/applications/${d.id}/edit`} className="btn btn--primary">{t("applications.continue")} <ArrowRight size={16} aria-hidden /></Link>
                  </li>
                ))}
              </ul>
              <button type="button" className="btn btn--tertiary resume__new" onClick={start} disabled={starting}>
                {starting ? t("apply.starting") : t("apply.new")}
              </button>
            </section>
          )}
          {type.data && (
            <section aria-labelledby="needs-title">
              <h2 id="needs-title" className="section__title">{t("county.type.needs")}</h2>
              <Needs slots={type.data.slots} />
            </section>
          )}
        </>
      )}
    </div>
  );
}
