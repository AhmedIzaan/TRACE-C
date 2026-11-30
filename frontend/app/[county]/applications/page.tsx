"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { usePortal, useRequireLogin } from "@/components/PortalShell";
import { Skeleton } from "@/components/ui";

/** The applications list is the signed-in home now; this address (in older links) leads there, through sign-in when needed. */
export default function Applications() {
  const { slug } = usePortal();
  const me = useRequireLogin();
  const router = useRouter();
  useEffect(() => { if (me) router.replace(`/${slug}`); }, [me, router, slug]);
  return <div className="portal portal--home" aria-busy="true"><Skeleton w="50%" h={40} /><Skeleton h={120} /></div>;
}
