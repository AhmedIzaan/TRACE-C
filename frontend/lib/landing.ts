import { api, type MyCounty } from "@/lib/api";

const staffRole = (c: MyCounty) => c.role !== "applicant" && c.role !== "outside_reviewer";

/** Where a person goes after signing in when nothing asked for a particular page. There are two doors (a county's page for applicants, `/login` for staff),
 *  but nobody should have to know which one they used: staff always arrive at their work, applicants at their county's applications.
 *  `portalSlug` is the county whose page the person signed in on, if any. */
export async function landingAfterLogin(portalSlug: string | null, fallback: string): Promise<string> {
  const counties = await api.myCounties().catch(() => [] as MyCounty[]);
  const staff = counties.some(staffRole);
  if (portalSlug) return counties.some((c) => c.slug === portalSlug && staffRole(c)) ? "/" : fallback;
  if (staff || counties.length === 0) return fallback;
  const home = counties.find((c) => c.role === "applicant");
  return home ? `/${home.slug}` : fallback;
}
