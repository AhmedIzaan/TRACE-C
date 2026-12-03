"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";

/** The chosen section of a page, kept in the address (`?tab=`): Back works, and a link can open a section. The first value is the default and carries no `?tab`. */
export function useUrlTab<T extends string>(values: readonly T[]): [T, (to: T) => void] {
  const params = useSearchParams();
  const router = useRouter();
  const path = usePathname();
  const raw = params.get("tab") as T | null;
  const tab = raw && values.includes(raw) ? raw : values[0];
  const set = (to: T) => {
    const q = new URLSearchParams(params.toString());
    if (to === values[0]) q.delete("tab"); else q.set("tab", to);
    router.push(`${path}${q.size ? `?${q}` : ""}`, { scroll: false });
  };
  return [tab, set];
}
