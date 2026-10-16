"use client";
import { useEffect, useRef, useState, useCallback } from "react";
import { api, API, imageUrl, label } from "@/lib/api";
import type { Point, PageOverview, Sample } from "@/lib/types";
import {
  rectangle,
  toPixels,
  pointString,
  focusScroll,
  fitPageScale,
} from "@/lib/geometry";
import { Notice, Loading } from "./ui";
export function SourceViewer({
  sample,
  selected,
}: {
  sample: Sample;
  selected: Point[] | null;
}) {
  const [page, setPage] = useState<PageOverview>();
  const [error, setError] = useState("");
  const [zoom, setZoom] = useState(1);
  const [imageReady, setImageReady] = useState(false);
  const [viewport, setViewport] = useState({ width: 600, height: 310 });
  const scroll = useRef<HTMLDivElement>(null);
  const pendingFocus = useRef<Point[] | null>(null);
  const role = Object.keys(sample.sides)[0] as "structural" | "geotechnical";
  const side = sample.sides[role]!;
  useEffect(() => {
    let alive = true;
    api
      .page(sample.sample_id)
      .then((p) => {
        if (
          p.sample_id !== sample.sample_id ||
          p.page_number !== side.page_number ||
          p.rotation !== side.page.page_rotation_degrees ||
          p.document_sha256 !== side.source.document_sha256 ||
          !Number.isFinite(p.scale_x) ||
          !Number.isFinite(p.scale_y) ||
          p.scale_x <= 0 ||
          p.scale_y <= 0 ||
          !(
            p.pixel_width > 0 &&
            p.pixel_height > 0 &&
            p.pixel_width * p.pixel_height <= 2_000_000
          )
        )
          throw new Error("Source-page identity or geometry mismatch");
        if (alive) setPage(p);
      })
      .catch((e) => {
        if (alive) setError(e.message);
      });
    return () => {
      alive = false;
    };
  }, [
    sample.sample_id,
    side.page_number,
    side.page.page_rotation_degrees,
    side.source.document_sha256,
  ]);
  useEffect(() => {
    const el = scroll.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => {
      if (el.clientWidth > 0 && el.clientHeight > 0)
        setViewport({ width: el.clientWidth, height: el.clientHeight });
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, [page]);
  const fitScale = page
    ? fitPageScale(
        page.pixel_width,
        page.pixel_height,
        viewport.width,
        viewport.height,
      )
    : 1;
  const focus = useCallback(
    (points: Point[]) => {
      pendingFocus.current = points;
      setZoom(8);
      setTimeout(() => {
        const el = scroll.current;
        if (el && page) {
          const mapped = toPixels(
            points,
            page.scale_x,
            page.scale_y,
            page.pixel_origin,
          );
          const scale =
            fitPageScale(
              page.pixel_width,
              page.pixel_height,
              el.clientWidth,
              el.clientHeight,
            ) * 8;
          el.scrollTo({
            ...focusScroll(mapped, scale, el.clientWidth, el.clientHeight),
            behavior: window.matchMedia?.("(prefers-reduced-motion: reduce)")
              .matches
              ? "instant"
              : "smooth",
          });
        }
      }, 80);
    },
    [page],
  );
  useEffect(() => {
    if (selected && page) {
      const frame = requestAnimationFrame(() => focus(selected));
      return () => cancelAnimationFrame(frame);
    }
  }, [selected, page, focus]);
  if (error)
    return (
      <Notice error>
        Source page unavailable: {error}. The crop alone is not an original-page
        verification.
      </Notice>
    );
  const crop = rectangle(side.context.crop_bbox_pdf);
  const render = side.render;
  return (
    <section className="source-panel" aria-label="Original PDF source">
      <div className="panel-heading">
        <div>
          <div className="eyebrow">AUTHORITATIVE SOURCE</div>
          <h2>Original document</h2>
        </div>
        <span className="page-label">Page {side.page_number}</span>
      </div>
      <div className="source-file">
        <strong>{side.source.document_name}</strong>
        <small>
          {label(role)} · {side.page.page_rotation_degrees}° rotation ·
          ROTATED_PAGE_POINTS
        </small>
      </div>
      <div className="viewer-tools">
        <button
          onClick={() => setZoom((z) => Math.max(1, z / 1.5))}
          aria-label="Zoom out"
        >
          −
        </button>
        <span>{Math.round(zoom * 100)}%</span>
        <button
          onClick={() => setZoom((z) => Math.min(32, z * 1.5))}
          aria-label="Zoom in"
        >
          +
        </button>
        <button
          onClick={() => {
            setZoom(1);
            scroll.current?.scrollTo(0, 0);
          }}
        >
          Fit page
        </button>
        <button onClick={() => focus(selected || crop)}>
          Focus {selected ? "observation" : "source region"}
        </button>
      </div>
      {!page ? (
        <Loading />
      ) : (
        <div
          className="page-canvas"
          ref={scroll}
          tabIndex={0}
          aria-label="Original page, scroll to pan; use zoom controls"
        >
          <svg
            role="img"
            aria-label={
              "Original PDF page " +
              page.page_number +
              " with registered crop highlighted"
            }
            viewBox={`0 0 ${page.pixel_width} ${page.pixel_height}`}
            style={{
              width: `${page.pixel_width * fitScale * zoom}px`,
              height: `${page.pixel_height * fitScale * zoom}px`,
            }}
          >
            <image
              href={API + page.image_url}
              width={page.pixel_width}
              height={page.pixel_height}
              onLoad={() => setImageReady(true)}
              onError={() =>
                setError("Original page image could not be loaded")
              }
            />
            <polygon
              className="registered-outline"
              points={pointString(
                toPixels(crop, page.scale_x, page.scale_y, page.pixel_origin),
              )}
              vectorEffect="non-scaling-stroke"
            />
            {selected && (
              <polygon
                className="observation-outline"
                points={pointString(
                  toPixels(
                    selected,
                    page.scale_x,
                    page.scale_y,
                    page.pixel_origin,
                  ),
                )}
                vectorEffect="non-scaling-stroke"
              />
            )}
          </svg>
        </div>
      )}
      {page && !imageReady && (
        <p className="viewer-note" role="status">
          Loading original page image…
        </p>
      )}
      <div className="viewer-legend">
        <span className="legend-crop">Registered source region</span>
        <span className="legend-observation">Selected observation</span>
      </div>
      <div className="crop-heading">
        <div>
          <h3>Registered crop</h3>
          <small>Original PDF → exact page → bounded source region</small>
        </div>
        <span>
          {render.pixel_width} × {render.pixel_height} px
        </span>
      </div>
      <div className="crop-canvas">
        <svg
          viewBox={`0 0 ${render.pixel_width} ${render.pixel_height}`}
          role="img"
          aria-label="Magnified original source crop"
        >
          <image
            href={imageUrl(sample.sample_id, role)}
            width={render.pixel_width}
            height={render.pixel_height}
          />
          {selected && (
            <polygon
              className="observation-outline"
              points={pointString(
                toPixels(
                  selected,
                  render.pixels_per_point_x,
                  render.pixels_per_point_y,
                  render.pixel_origin,
                ),
              )}
              vectorEffect="non-scaling-stroke"
            />
          )}
        </svg>
      </div>
      <p className="viewer-note">
        Low-resolution page overview; crop retained at its registered
        resolution. Model boxes are displayed unchanged and may miss visible
        glyphs.
      </p>
      <details className="provenance">
        <summary>Source provenance & geometry</summary>
        <dl>
          <dt>PDF SHA-256</dt>
          <dd>{side.source.document_sha256}</dd>
          <dt>Crop PNG SHA-256</dt>
          <dd>{side.png_sha256 || "Not recorded"}</dd>
          <dt>Registered bounds</dt>
          <dd>{JSON.stringify(side.context.crop_bbox_pdf)}</dd>
          <dt>Page size / points</dt>
          <dd>
            {side.page.page_width_points} × {side.page.page_height_points}
          </dd>
          <dt>Context limits</dt>
          <dd>
            {side.capability_assessment.context_limitations
              .map(label)
              .join(" · ") || "No additional limitation recorded"}
          </dd>
        </dl>
      </details>
    </section>
  );
}
