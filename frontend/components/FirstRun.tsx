"use client";

import { ArrowRight, Checkmark, Close } from "@carbon/icons-react";
import Link from "next/link";
import { useState } from "react";
import { api } from "@/lib/api";
import { useCounty } from "@/lib/county";
import { useApi } from "@/lib/useApi";

type Item = { key: string; label: string; done: boolean; href: string; action: string };

const keyOf = (slug: string) => `firstrun-dismissed:${slug}`;
const dismissed = (slug: string) => { try { return localStorage.getItem(keyOf(slug)) === "1"; } catch { return false; } };

/** A new county's first four steps, for its admin: a logo, a published permit type, a reviewer invited, a first application. Every row is read from the county's real state, so it can never
 * disagree with the pages it links to; nothing is stored except that the admin dismissed it. Reviewers never see it. */
export default function FirstRun({ hasProjects }: { hasProjects: boolean }) {
  const { active } = useCounty();
  const slug = active?.slug ?? "";
  const access = useApi(active ? `access:${slug}` : null, api.access);
  const admin = !!access.data?.actions.includes("member.manage");
  const settings = useApi(admin ? `settings:${slug}` : null, api.settings);
  const types = useApi(admin ? `permit-types:${slug}` : null, api.permitTypes);
  const members = useApi(admin ? "members" : null, api.members);
  const [hidden, setHidden] = useState(() => (typeof window === "undefined" ? false : dismissed(slug)));

  if (!admin || hidden || !settings.data || !types.data || !members.data) return null;
  const items: Item[] = [
    { key: "logo", label: "Add your county's logo and contact details", done: !!settings.data.content.branding?.logo, href: "/settings/county", action: "Branding" },
    { key: "type", label: "Publish a permit type so applicants can apply", done: types.data.some((t) => t.active && t.current), href: "/settings/permit-types", action: "Permit types" },
    { key: "people", label: "Invite a reviewer", done: members.data.members.length > 1 || members.data.invitations.length > 0, href: "/members", action: "Members" },
    { key: "first", label: "Receive the first application", done: hasProjects, href: "/projects/new", action: "Enter one yourself" },
  ];
  if (items.every((i) => i.done)) return null;
  const left = items.filter((i) => !i.done).length;
  return (
    <section className="firstrun" aria-labelledby="fr-title">
      <div className="firstrun__head">
        <h2 id="fr-title" className="section__title">Set up {active?.name}</h2>
        <p className="helper">{left === 1 ? "One step left." : `${left} steps left.`}</p>
        <button className="btn btn--ghost btn--sm" onClick={() => { try { localStorage.setItem(keyOf(slug), "1"); } catch { /* the card returns next visit */ } setHidden(true); }} aria-label="Hide the setup steps"><Close size={16} aria-hidden /></button>
      </div>
      <ol className="firstrun__list">
        {items.map((i) => (
          <li key={i.key} className="firstrun__item" data-done={i.done}>
            <span className="journey__node" data-status={i.done ? "done" : "todo"} aria-hidden>{i.done ? <Checkmark size={16} /> : null}</span>
            <span className="firstrun__label">{i.label}<span className="sr-only">{i.done ? ", done" : ", not yet"}</span></span>
            {!i.done && <Link href={i.href} className="btn btn--tertiary btn--sm">{i.action} <ArrowRight size={16} aria-hidden /></Link>}
          </li>
        ))}
      </ol>
    </section>
  );
}
