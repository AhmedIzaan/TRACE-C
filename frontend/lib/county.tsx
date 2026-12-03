"use client";

import { createContext, useContext, useMemo, type ReactNode } from "react";
import { api, setActiveCounty, type MyCounty } from "./api";
import { useApi } from "./useApi";

/** The county the staff workspace works in. It comes from the user's roles (`GET /me/counties`), not from the build: a user with a role in
 * several counties picks one in the top bar (kept in this browser), a platform root can pick any. Applicant-only counties are not workspaces. */
type CountyState = {
  loading: boolean;
  error?: string;
  /** Counties with a staff role (or every county, for a root), by name. */
  counties: MyCounty[];
  active: MyCounty | null;
  /** Make `slug` the active county and reload the page (what is on screen belongs to the old county). */
  choose: (slug: string) => void;
};

const Ctx = createContext<CountyState | null>(null);
const STORE = "county";

const remembered = () => { try { return localStorage.getItem(STORE); } catch { return null; } };
const remember = (slug: string) => { try { localStorage.setItem(STORE, slug); } catch { /* private window: the choice lasts until the reload */ } };

/** Pages that need no county: the platform list and the second-factor page. */
export const NO_COUNTY_PAGES = ["/platform", "/mfa", "/account"];

export function CountyProvider({ children }: { children: ReactNode }) {
  const list = useApi("counties", api.myCounties);
  const counties = useMemo(() => (list.data ?? []).filter((c) => c.role !== "applicant"), [list.data]);
  const active = useMemo(() => {
    if (!counties.length) return null;
    const saved = remembered();
    return counties.find((c) => c.slug === saved) ?? counties[0];
  }, [counties]);
  // Set while rendering: the pages below fetch in their effects, which run before this component's own.
  setActiveCounty(active ? { slug: active.slug, id: active.id, root: active.role === "platform", name: active.name } : null);

  const value: CountyState = {
    loading: list.loading && !list.data, error: list.error, counties, active,
    choose: (slug) => {
      remember(slug);
      const path = window.location.pathname;
      // A project belongs to one county, and the platform pages are not about one: go to the workspace's start; elsewhere stay on the page.
      window.location.assign(path.startsWith("/projects/") || NO_COUNTY_PAGES.includes(path) ? "/" : path + window.location.search);
    },
  };
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useCounty(): CountyState {
  const state = useContext(Ctx);
  if (!state) throw new Error("useCounty is used inside the staff workspace");
  return state;
}
