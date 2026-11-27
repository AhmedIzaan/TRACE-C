"use client";

import { Close } from "@carbon/icons-react";
import Link from "next/link";
import { useState } from "react";
import { t } from "@/lib/i18n";

/** The black strip above the page: one line, one underlined link and a close control. Closing hides it for this visit only. */
export default function Announce({ href }: { href: string }) {
  const [shown, setShown] = useState(true);
  if (!shown) return null;
  return (
    <aside className="wl-announce" aria-label={t("welcome.announce.label")}>
      <p><span>{t("welcome.announce.text")}</span> <Link href={href}>{t("welcome.announce.cta")}</Link></p>
      <button type="button" className="wl-announce__x" aria-label={t("welcome.announce.close")} onClick={() => setShown(false)}><Close size={16} aria-hidden /></button>
    </aside>
  );
}
