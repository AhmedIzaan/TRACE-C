"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import type { Dataset, Sample } from "@/lib/types";
import { library, datasetName, imageUrl, label, sampleTitle } from "@/lib/api";
import { Loading, Notice } from "./ui";
import { Jobs } from "./jobs";
export function SampleCard({ sample }: { sample: Sample }) {
  const role = Object.keys(sample.sides)[0] as "structural" | "geotechnical";
  const side = sample.sides[role]!;
  const assessment = side.capability_assessment;
  return (
    <article className="sample-card">
      <Link
        href={"/samples/" + sample.sample_id}
        className="sample-image"
        aria-label={"Inspect " + label(sample.topic)}
      >
        <img
          src={imageUrl(sample.sample_id, role)}
          alt={label(sample.topic) + " source crop"}
        />
        <span className="page-tag">PDF PAGE {side.page_number}</span>
      </Link>
      <div className="sample-card-body">
        <div className="eyebrow">
          <span>{datasetName(sample.dataset_id)}</span>
          <span className={"role-tag " + role}>{role}</span>
        </div>
        <h2>
          <Link href={"/samples/" + sample.sample_id}>
            {sampleTitle(sample)}
          </Link>
        </h2>
        <p className="file-name">{side.source.document_name}</p>
        <div className="capabilities">
          <span>
            {assessment.native_text_available ? "Native text" : "Visual source"}
          </span>
          <span>
            {assessment.ocr_likely_needed
              ? "OCR likely needed"
              : "Bounded OCR available"}
          </span>
          {assessment.gemini_visual_useful && <span>Visual investigation</span>}
        </div>
        <p className="context-note">
          {assessment.context_limitations.map(label).join(" · ") ||
            "Scope requires review"}
        </p>
        <div className="card-bottom">
          <span className="validated">✓ Source validated</span>
          <Link href={"/samples/" + sample.sample_id}>
            Open extraction workspace <span aria-hidden="true">↗</span>
          </Link>
        </div>
      </div>
    </article>
  );
}
export function Library({ overview = false }: { overview?: boolean }) {
  const [data, setData] = useState<{
    datasets: Dataset[];
    samples: Sample[];
  }>();
  const [error, setError] = useState("");
  const [dataset, setDataset] = useState("all");
  const [role, setRole] = useState("all");
  const [topic, setTopic] = useState("all");
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    let alive = true;
    library()
      .then((d) => {
        if (alive) {
          setData(d);
          setError("");
        }
      })
      .catch((e) => {
        if (alive) setError(e.message);
      });
    return () => {
      alive = false;
    };
  }, [retry]);
  if (error)
    return (
      <>
        <Notice error>{error}</Notice>
        <button className="button" onClick={() => setRetry((x) => x + 1)}>
          Retry connection
        </button>
      </>
    );
  if (!data) return <Loading />;
  const samples = data.samples.filter(
    (s) =>
      (dataset === "all" || s.dataset_id === dataset) &&
      (role === "all" || role in s.sides) &&
      (topic === "all" || s.topic === topic),
  );
  return (
    <>
      <div className="page-heading">
        <div className="eyebrow">
          {overview ? "TRACE-C / PROJECT OVERVIEW" : "DEVELOPMENT LIBRARY"}
        </div>
        <h1>
          {overview
            ? "Engineering evidence.\nConnected to its source."
            : "Sample library"}
        </h1>
        <p>
          {overview
            ? "Inspect authentic drawings and reports, follow extraction, and review every observation at its source."
            : "Prepared source regions. Original documents, transparent provenance, no manual crop selection."}
        </p>
      </div>
      {overview && (
        <Link className="button primary overview-action" href="/samples">
          Explore sample library <span aria-hidden="true">↗</span>
        </Link>
      )}
      {overview && (
        <>
          <div className="stats">
            <div>
              <span>Development datasets</span>
              <strong>
                {data.datasets.length.toString().padStart(2, "0")}
              </strong>
              <small>
                {data.datasets
                  .map((d) => datasetName(d.dataset_id))
                  .join(" · ")}
              </small>
            </div>
            <div>
              <span>Registered samples</span>
              <strong>{data.samples.length.toString().padStart(2, "0")}</strong>
              <small>Source and geometry validated</small>
            </div>
            <div>
              <span>Document roles</span>
              <strong>
                {new Set(data.samples.flatMap((s) => Object.keys(s.sides))).size
                  .toString()
                  .padStart(2, "0")}
              </strong>
              <small>Structural · Geotechnical</small>
            </div>
            <div className="stat-note">
              <span>REVIEW-FIRST ARCHITECTURE</span>
              <p>
                Extracted does not mean
                <br />
                engineering approved.
              </p>
              <small>Cloud inference requires exact consent.</small>
            </div>
          </div>
          <div className="dataset-strip">
            {data.datasets.map((d) => (
              <button
                className="dataset-summary"
                key={d.dataset_id}
                onClick={() => setDataset(d.dataset_id)}
              >
                <span className="dataset-monogram">
                  {datasetName(d.dataset_id).slice(0, 2).toUpperCase()}
                </span>
                <span>
                  <strong>{datasetName(d.dataset_id)}</strong>
                  <small>
                    {d.sample_count} prepared samples · Source validated
                  </small>
                </span>
                <span aria-hidden="true">↗</span>
              </button>
            ))}
          </div>
        </>
      )}
      <section aria-labelledby="library-title">
        <div className="section-heading">
          <div>
            <h2 id="library-title">
              {overview
                ? "Explore the evidence library"
                : "Registered source regions"}
            </h2>
            <p>
              Single-sided samples. Shared topics do not establish engineering
              matches.
            </p>
          </div>
          <span className="count">
            {samples.length} / {data.samples.length} samples
          </span>
        </div>
        <div className="filters">
          <label>
            Dataset
            <select
              aria-label="Dataset"
              value={dataset}
              onChange={(e) => setDataset(e.target.value)}
            >
              <option value="all">All datasets</option>
              {data.datasets.map((d) => (
                <option key={d.dataset_id} value={d.dataset_id}>
                  {datasetName(d.dataset_id)}
                </option>
              ))}
            </select>
          </label>
          <label>
            Document role
            <select
              aria-label="Document role"
              value={role}
              onChange={(e) => setRole(e.target.value)}
            >
              <option value="all">All roles</option>
              <option value="structural">Structural</option>
              <option value="geotechnical">Geotechnical</option>
            </select>
          </label>
          <label>
            Engineering topic
            <select
              aria-label="Engineering topic"
              value={topic}
              onChange={(e) => setTopic(e.target.value)}
            >
              <option value="all">All topics</option>
              {[...new Set(data.samples.map((s) => s.topic))].map((t) => (
                <option key={t} value={t}>
                  {label(t)}
                </option>
              ))}
            </select>
          </label>
          <button
            className="text-button"
            onClick={() => {
              setDataset("all");
              setRole("all");
              setTopic("all");
            }}
          >
            Reset filters
          </button>
        </div>
        <div className="sample-grid">
          {samples.map((s) => (
            <SampleCard key={s.sample_id} sample={s} />
          ))}
        </div>
        {!samples.length && <Notice>No samples match these filters.</Notice>}
      </section>
      {overview && (
        <section className="recent-runs">
          <Jobs compact />
        </section>
      )}
    </>
  );
}
