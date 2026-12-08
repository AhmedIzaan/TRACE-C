"use client";

import { api } from "@/lib/api";
import { useCounty } from "@/lib/county";
import { useApi } from "@/lib/useApi";

/** May this person do `action` in the county they are working in? The server decides every request; this only keeps buttons out of sight that
 *  would not be theirs to press. Not known yet counts as "no", so nothing flashes in and out. */
export function useMay(): (action: string) => boolean {
  const { active } = useCounty();
  const access = useApi(active ? `access:${active.slug}` : null, api.access);
  return (action: string) => !!access.data?.actions.includes(action);
}
