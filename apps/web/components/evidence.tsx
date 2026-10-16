"use client";
import { useId, useState } from "react";
import { navigateTabs } from "@/lib/tabs";
import type { Point, ResultSide, Token } from "@/lib/types";
import { label } from "@/lib/api";
import { Badge, Notice, Value } from "./ui";
export function EvidencePanel({
  side,
  onSelect,
}: {
  side: ResultSide;
  onSelect: (points: Point[]) => void;
}) {
  const panelId = useId();
  const [tab, setTab] = useState("evidence");
  const [reader, setReader] = useState("native");
  const tokens = side.tokens || [];
  const native = tokens.filter((t) =>
    (side.native_token_ids || []).includes(t.token_id),
  );
  const primary =
    side.primary_observations ||
    side.stage_observations?.PADDLE_OCR?.tokens ||
    [];
  const secondary =
    side.secondary_observations ||
    side.stage_observations?.DOCTR_VERIFICATION?.tokens ||
    [];
  const proposals = side.visual_proposals || [];
  const selected =
    reader === "native" ? native : reader === "paddle" ? primary : secondary;
  function cite(ids: string[]) {
    const t = tokens.find((t) => ids?.includes(t.token_id));
    if (t) onSelect(t.polygon_pdf);
  }
  function token(t: Token) {
    return (
      <button
        key={t.token_id}
        className="reading-card"
        onClick={() => onSelect(t.polygon_pdf)}
      >
        <div className="record-heading">
          <span>{t.engine || "Source observation"}</span>
          <Badge value={t.review_action || "REVIEW_REQUIRED"} />
        </div>
        <p>{t.text}</p>
        <small>{t.token_id}</small>
        {t.confidence != null && (
          <small>
            Recorded recognition confidence: {t.confidence.toFixed(4)} · not
            engineering verification
          </small>
        )}
        <span className="source-link">Locate on source ↗</span>
      </button>
    );
  }
  return (
    <>
      <div
        className="tabs"
        role="tablist"
        aria-label="Results view"
        onKeyDown={navigateTabs}
      >
        {[
          ["evidence", "Evidence"],
          ["readers", "Reader observations"],
          ["semantic", "Semantic v2"],
        ].map(([id, title]) => (
          <button
            key={id}
            role="tab"
            aria-selected={tab === id}
            tabIndex={tab === id ? 0 : -1}
            id={panelId + "-" + id}
            aria-controls={panelId}
            onClick={() => setTab(id)}
          >
            {title}
          </button>
        ))}
      </div>
      <div
        className="result-content"
        role="tabpanel"
        id={panelId}
        aria-labelledby={panelId + "-" + tab}
      >
        <Notice>
          FOUND indicates software source grounding. All engineering
          applicability requires human review.
        </Notice>
        {tab === "evidence" && (
          <>
            {!(side.evidence_v1 || []).length && (
              <Notice>
                No canonical v1 evidence was established. Inspect observations
                and unresolved reasons.
              </Notice>
            )}
            {(side.evidence_v1 || []).map((e) => (
              <article className="evidence-card" key={e.evidence_id}>
                <div className="record-heading">
                  <strong>{label(e.kind || "Evidence")}</strong>
                  <Badge value={e.status} />
                </div>
                <p className="evidence-quote">
                  {e.quote || e.raw_value || "No source-supported value"}
                </p>
                <dl className="value-grid">
                  <dt>Raw value</dt>
                  <dd>
                    <Value value={e.raw_value} />
                    {e.raw_unit ? " " + e.raw_unit : ""}
                  </dd>
                  <dt>Normalized</dt>
                  <dd>
                    <Value value={e.value} />
                    {e.unit ? " " + e.unit : ""}
                  </dd>
                  <dt>Applicability</dt>
                  <dd>
                    <Value value={e.applicability} />
                  </dd>
                  <dt>Qualifier</dt>
                  <dd>
                    <Value value={e.qualifier} />
                  </dd>
                  <dt>Method</dt>
                  <dd>{e.extraction_method || "Not recorded"}</dd>
                </dl>
                {(e.reason_codes?.length ?? 0) > 0 && (
                  <p className="review-reason">
                    {e.reason_codes?.map(label).join(" · ")}
                  </p>
                )}
                <button
                  className="source-link"
                  onClick={() => cite(e.source_token_ids)}
                  disabled={
                    !e.source_token_ids?.some((id) =>
                      tokens.some((t) => t.token_id === id),
                    )
                  }
                >
                  Page {side.page?.page_number} · Locate citation ↗
                </button>
              </article>
            ))}
          </>
        )}
        {tab === "readers" && (
          <>
            <div
              className="reader-tabs"
              role="tablist"
              aria-label="Reader selection"
              onKeyDown={navigateTabs}
            >
              {[
                ["native", `Native (${native.length})`],
                ["paddle", `PaddleOCR (${primary.length})`],
                ["doctr", `docTR (${secondary.length})`],
                ["gemini", `Gemini (${proposals.length})`],
              ].map(([id, title]) => (
                <button
                  key={id}
                  role="tab"
                  aria-selected={reader === id}
                  tabIndex={reader === id ? 0 : -1}
                  onClick={() => setReader(id)}
                >
                  {title}
                </button>
              ))}
            </div>
            <p className="muted">
              Independent hypotheses from the same registered region. Reader
              agreement does not establish correctness.
            </p>
            {reader === "gemini" ? (
              <>
                {!proposals.length ? (
                  <Notice>
                    Gemini not executed or not authorized for this run. This
                    interface cannot grant cloud permission.
                  </Notice>
                ) : (
                  <>
                    <Notice>
                      Visual proposals only. Inspect the unchanged box for
                      decimal and complete glyph enclosure.
                    </Notice>
                    {proposals.map((p) => (
                      <button
                        className="reading-card"
                        key={p.id}
                        onClick={() => onSelect(p.polygon_pdf)}
                      >
                        <div className="record-heading">
                          <span>
                            {p.provider} / {p.model}
                          </span>
                          <Badge value={p.status} />
                        </div>
                        <p>{p.observation.text}</p>
                        <small>
                          {p.evidence_status} · quantity{" "}
                          {p.observation.quantity ?? "not stated"} · unit{" "}
                          {p.observation.unit ?? "not stated"}
                        </small>
                        <small>
                          Pixel box {JSON.stringify(p.observation.bbox_px)}
                        </small>
                        <span className="source-link">
                          Inspect model box on source ↗
                        </span>
                      </button>
                    ))}
                  </>
                )}
              </>
            ) : (
              <>
                {!selected.length && (
                  <Notice>
                    No observations available for this reader in this run.
                  </Notice>
                )}
                {selected.map(token)}
              </>
            )}
          </>
        )}
        {tab === "semantic" && (
          <>
            {side.role === "geotechnical" ? (
              <Notice>
                Geotechnical semantic v2 is not implemented. Existing
                geotechnical v1 outputs remain available in Evidence.
              </Notice>
            ) : !(side.semantic_v2 || []).length ? (
              <Notice>No source-grounded semantic candidates available.</Notice>
            ) : (
              side.semantic_v2?.map((c) => (
                <article className="evidence-card" key={c.id}>
                  <div className="record-heading">
                    <strong>{c.raw_value}</strong>
                    <Badge value={c.evidence_status} />
                  </div>
                  <dl className="value-grid">
                    <dt>Subject</dt>
                    <dd>
                      <Value value={c.subject} />
                    </dd>
                    <dt>Predicate</dt>
                    <dd>
                      <Value value={c.predicate} />
                    </dd>
                    <dt>Normalized</dt>
                    <dd>
                      <Value value={c.normalized_value} />
                    </dd>
                    <dt>Unit</dt>
                    <dd>
                      <Value value={c.unit} />
                    </dd>
                    <dt>Qualifier</dt>
                    <dd>
                      <Value value={c.qualifier} />
                    </dd>
                    <dt>Conditions</dt>
                    <dd>
                      <Value value={c.conditions} />
                    </dd>
                    <dt>Association</dt>
                    <dd>{label(c.association_status)}</dd>
                  </dl>
                  <p className="review-reason">
                    {(c.unresolved_reasons || []).map(label).join(" · ")}
                  </p>
                  <button
                    className="source-link"
                    onClick={() => onSelect(c.provenance.polygon_pdf)}
                  >
                    Page {c.source.page_number} · Locate proposal ↗
                  </button>
                </article>
              ))
            )}
          </>
        )}
        {side.unresolved_reasons?.length > 0 && (
          <details className="provenance">
            <summary>Unresolved processing and scope</summary>
            <ul>
              {side.unresolved_reasons.map((reason) => (
                <li key={reason}>{label(reason)}</li>
              ))}
            </ul>
          </details>
        )}
      </div>
    </>
  );
}
