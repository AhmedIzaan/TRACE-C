"use client";

import { ArrowLeft } from "@carbon/icons-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect } from "react";
import Needs from "@/components/Needs";
import { usePortal } from "@/components/PortalShell";
import { Empty, LoadError, Notice, Skeleton } from "@/components/ui";
import { api } from "@/lib/api";
import { useApi } from "@/lib/useApi";

/** Where "Start" leads (T3.1, T3.2). The session is checked here: no login, off to the county's login and back. The wizard itself is T3.3. */
export default function Apply() {
  const { permitType } = useParams<{ permitType: string }>();
  const { slug, county, me } = usePortal();
  const router = useRouter();
  const type = useApi(`public-type:${slug}:${permitType}`, () => api.publicPermitType(slug, permitType));
  const here = `/${slug}/apply/${permitType}`;

  useEffect(() => {
    if (me === null) router.replace(`/${slug}/login?next=${encodeURIComponent(here)}`);
  }, [me, router, slug, here]);

  if (!me) return <div className="portal"><Skeleton w="40%" h={32} /><Skeleton w="60%" h={14} style={{ marginTop: 16 }} /></div>;
  const closed = !type.data && /not found/i.test(type.error ?? "");
  return (
    <div className="portal portal--narrow enter">
      <Link href={`/${slug}`} className="portal__back"><ArrowLeft size={16} aria-hidden /> {county.branding.display_name || county.name}</Link>
      {closed ? (
        <Empty title="This permit is not open for applications">Choose another permit type on the county&apos;s page.</Empty>
      ) : (
        <>
          <h1 className="page-title">{type.data ? `Apply for ${type.data.name}` : "Your application"}</h1>
          <p className="page-sub">Signed in as {me.name} ({me.email}).</p>
          {!me.email_verified && (
            <Notice tone="yellow" title="Confirm your email address">We sent you a link when you created your account. Open it when you can; you do not need it to continue.</Notice>
          )}
          <Notice tone="blue" title="The application form is not ready yet.">
            The step-by-step form, uploads and submission arrive in the next release (T3.3). Your account is ready, and this page is where you will land.
          </Notice>
          {type.error && !type.data && <LoadError what="this permit type" message={type.error} onRetry={type.reload} />}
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
