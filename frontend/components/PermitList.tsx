"use client";

import { ArrowRight } from "@/components/icons";
import Link from "next/link";
import { Empty, LoadError, Skeleton } from "@/components/ui";
import { api } from "@/lib/api";
import { t } from "@/lib/i18n";
import { useApi } from "@/lib/useApi";

/** What a person can apply for in this county: one row per permit type, the whole row leading to that permit's page (what it needs, and Start). The checklists are not repeated here. */
export default function PermitList({ slug, level = "h2", compact = false }: { slug: string; level?: "h2" | "h3"; compact?: boolean }) {
  const types = useApi(`public-types:${slug}`, () => api.publicPermitTypes(slug));
  const Name = level === "h2" ? "h2" : "h3";
  if (types.error && !types.data) return <LoadError what={t("county.types.what")} message={types.error} onRetry={types.reload} />;
  if (!types.data) return <div style={{ display: "grid", gap: 12 }} aria-busy="true"><Skeleton h={72} /><Skeleton h={72} /></div>;
  if (types.data.length === 0) return <Empty scene="sheets" title={t("county.types.empty.title")}>{t("county.types.empty.text")}</Empty>;
  return (
    <ul className={`permits${compact ? " permits--compact" : ""}`}>
      {types.data.map((p) => (
        <li key={p.key} className="permits__item">
          <div className="permits__text">
            <Name className="permits__name"><Link href={`/${slug}/apply/${p.key}`} className="permits__link">{p.name}</Link></Name>
            {!compact && p.description && <p className="permits__desc">{p.description}</p>}
          </div>
          <span className="permits__go" aria-hidden>{!compact && t("permits.open")} <ArrowRight size={16} /></span>
        </li>
      ))}
    </ul>
  );
}
