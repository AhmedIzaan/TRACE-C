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
        <p className="helper">Opening your application…</p>
      </div>
    );
  }
  return (
    <div className="portal portal--narrow enter">
      <Link href={`/${slug}`} className="portal__back"><ArrowLeft size={16} aria-hidden /> {county.branding.display_name || county.name}</Link>
      {closed ? (
        <Empty title="This permit is not open for applications">Choose another permit type on the county&apos;s page.</Empty>
      ) : (
        <>
          <h1 className="page-title">{type.data ? `Apply for ${type.data.name}` : "Your application"}</h1>
          {type.error && !type.data && <LoadError what="this permit type" message={type.error} onRetry={type.reload} />}
          {mine.error && !mine.data && <LoadError what="your applications" message={mine.error} onRetry={mine.reload} />}
          {failed && <Notice tone="red" title="The application could not be started">{failed}</Notice>}
          {drafts.length > 0 && (
            <section aria-labelledby="drafts-title" className="resume">
              <h2 id="drafts-title" className="section__title">You have {drafts.length === 1 ? "an application" : "applications"} in progress</h2>
              <ul className="applist">
                {drafts.map((d) => (
                  <li key={d.id} className="applist__item">
                    <div className="applist__text">
                      <span className="applist__name">{d.name}</span>
                      <span className="helper">Last saved {fmtDateTime(d.updated_at ?? d.created_at)}</span>
                    </div>
                    <Link href={`/${slug}/applications/${d.id}/edit`} className="btn btn--primary">Continue <ArrowRight size={16} aria-hidden /></Link>
                  </li>
                ))}
              </ul>
              <button type="button" className="btn btn--tertiary resume__new" onClick={start} disabled={starting}>
                {starting ? "Starting…" : "Start a new application"}
              </button>
            </section>
          )}
          {type.data && (
            <section aria-labelledby="needs-title">
              <h2 id="needs-title" className="section__title">What you&apos;ll need</h2>
              <Needs slots={type.data.slots} />
            </section>
          )}
        </>
      )}
    </div>
  );
}
