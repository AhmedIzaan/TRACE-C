import { CheckmarkFilled, CircleDash, ErrorFilled, WarningAltFilled } from "@carbon/icons-react";
import type { ComponentType } from "react";
import type { CompareStatus, Fact } from "./api";
import type { TagTone } from "@/components/ui";

/**
 * Display names and groups for fact topics. The topics themselves come from the backend (pipeline/data/fact_topics.yaml);
 * a topic that is not listed here still shows, under "Other", with its key made readable.
 */
export const GROUPS = ["Soil and foundations", "Seismic", "Loads", "Materials", "Codes", "Other"] as const;
export type Group = (typeof GROUPS)[number];

const T: Record<string, [Group, string]> = {
  allowable_bearing: ["Soil and foundations", "Allowable bearing pressure"],
  bearing_increase_depth: ["Soil and foundations", "Bearing increase per foot of depth"],
  bearing_increase_width: ["Soil and foundations", "Bearing increase per foot of width"],
  bearing_max: ["Soil and foundations", "Maximum bearing pressure"],
  short_term_increase: ["Soil and foundations", "Short-term increase in bearing"],
  min_footing_depth: ["Soil and foundations", "Minimum footing depth"],
  min_footing_width: ["Soil and foundations", "Minimum footing width"],
  passive_pressure: ["Soil and foundations", "Passive earth pressure"],
  passive_max: ["Soil and foundations", "Maximum passive pressure"],
  active_pressure: ["Soil and foundations", "Active earth pressure"],
  at_rest_pressure: ["Soil and foundations", "At-rest earth pressure"],
  friction_coefficient: ["Soil and foundations", "Friction coefficient"],
  passive_reduction_combined: ["Soil and foundations", "Passive reduction with friction"],
  expansion_index: ["Soil and foundations", "Expansion index"],
  defers_to: ["Soil and foundations", "Design values taken from"],
  site_class: ["Seismic", "Site class"],
  ss: ["Seismic", "Spectral acceleration Ss (0.2 s)"],
  s1: ["Seismic", "Spectral acceleration S1 (1.0 s)"],
  fa: ["Seismic", "Site coefficient Fa"],
  fv: ["Seismic", "Site coefficient Fv"],
  sms: ["Seismic", "SMS"],
  sm1: ["Seismic", "SM1"],
  sds: ["Seismic", "SDS"],
  sd1: ["Seismic", "SD1"],
  pga_m: ["Seismic", "Peak ground acceleration PGAM"],
  seismic_design_category: ["Seismic", "Seismic design category"],
  risk_category: ["Seismic", "Risk category"],
  wind_speed: ["Loads", "Design wind speed"],
  wind_exposure: ["Loads", "Wind exposure"],
  concrete_fc: ["Materials", "Concrete strength f′c"],
  rebar_grade: ["Materials", "Reinforcing steel"],
  steel_grade: ["Materials", "Structural steel"],
  building_code: ["Codes", "Building code"],
};

export function topicInfo(topic: string): { group: Group; label: string } {
  const hit = T[topic];
  if (hit) return { group: hit[0], label: hit[1] };
  const words = topic.replace(/_/g, " ");
  return { group: "Other", label: words.charAt(0).toUpperCase() + words.slice(1) };
}

/** "3,000 psf". Units that only say how to compare ("text", "ratio") are not shown. */
export function factValue(f: Pick<Fact, "value_text" | "unit">) {
  const unit = f.unit && f.unit !== "text" && f.unit !== "ratio" ? ` ${f.unit}` : "";
  return `${f.value_text}${unit}`;
}

/** A value for a sentence or a table cell: long printed text is cut, the full quote stays one click away. */
export const factValueShort = (f: Pick<Fact, "value_text" | "unit">, n = 60) => {
  const v = factValue(f);
  return v.length > n ? `${v.slice(0, n).trimEnd()}…` : v;
};

export const SOURCE_LABEL: Record<Fact["source"], string> = { note: "Drawing note", table: "Table", page: "Report text" };

/** Why a fact is held back, in words. `checks` holds the reason the pipeline gave. */
export function factProblem(f: Fact): string | null {
  if (f.ok) return null;
  const reasons = Object.values(f.info.checks ?? {});
  return reasons.length ? reasons.join("; ") : "The pipeline could not confirm this value.";
}

type Icon = ComponentType<{ size?: number | string; "aria-hidden"?: boolean }>;
/** Labels for a compare row (every topic, agreeing or not). Which rows are findings comes from the stored findings. */
export const COMPARE: Record<CompareStatus, { label: string; tone: TagTone; icon: Icon; rank: number; hint: string }> = {
  differs: { label: "Differs", tone: "red", icon: ErrorFilled, rank: 0, hint: "The drawings and the reports give different values." },
  matches_older: { label: "Older report only", tone: "yellow", icon: WarningAltFilled, rank: 1, hint: "The drawings match an older report, not the newest one." },
  matches_latest: { label: "Latest report", tone: "green", icon: CheckmarkFilled, rank: 2, hint: "The drawings match the newest report. Older reports differ." },
  match: { label: "Matches", tone: "green", icon: CheckmarkFilled, rank: 3, hint: "The drawings and every report agree." },
  drawing_only: { label: "Not in reports", tone: "gray", icon: CircleDash, rank: 4, hint: "Shown on the drawings; no report states it." },
  report_only: { label: "Not on drawings", tone: "gray", icon: CircleDash, rank: 5, hint: "A report states it; the drawings do not." },
};
