"use client";

import Link from "next/link";
import { useStaffGroups } from "@/lib/staffNav";

/** The staff side menu: every section the person may open, always visible. Inside a project it narrows to icons beside the project's own menu; on a phone it gives way to the bar's Menu. */
export default function StaffNav({ rail }: { rail: boolean }) {
  const groups = useStaffGroups();
  return (
    <nav className={`gnav${rail ? " gnav--rail" : ""}`} aria-label="Workspace">
      {groups.map((g) => (
        <div key={g.id} className="gnav__group" role="group" aria-labelledby={`gn-${g.id}`}>
          <p id={`gn-${g.id}`} className="gnav__heading">{g.label}</p>
          <ul>
            {g.links.map((l) => (
              <li key={l.href}>
                <Link href={l.href} className="gnav__link" aria-current={l.current ? "page" : undefined} title={l.label}>
                  {l.icon}<span className="gnav__label">{l.label}</span>
                </Link>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </nav>
  );
}
