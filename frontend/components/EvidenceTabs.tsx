"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEvidenceTabs } from "@/lib/evidence";

/** The tab strip over the evidence pages (sheets, references, drawing notes, design values, report outlines, compare, versions): one place in
 *  the side menu, these are its parts. The number is what is still to check. */
export default function EvidenceTabs() {
  const tabs = useEvidenceTabs();
  const path = usePathname();
  return (
    <nav className="etabs" aria-label="Evidence">
      <span className="etabs__name">Evidence</span>
      <ul>
        {tabs.map((t) => (
          <li key={t.href}>
            <Link href={t.href} className="etabs__tab" aria-current={path.startsWith(t.href) ? "page" : undefined}>
              {t.label}
              {t.todo !== undefined && t.todo > 0 && <span className="etabs__n">{t.todo}<span className="sr-only"> to check</span></span>}
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}
