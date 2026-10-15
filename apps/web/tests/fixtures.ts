// Synthetic UI contract fixtures only. Never bundled into application routes.
import type { Sample, Job, ResultSide } from "@/lib/types";
export const samples: Sample[] = Array.from({ length: 5 }, (_, i) => {
  const role = i === 0 || i === 3 ? "geotechnical" : "structural";
  return {
    sample_id: "synthetic-" + i,
    dataset_id: i < 3 ? "oaks" : "san_gabriel",
    project_id: "synthetic-project",
    topic: "synthetic_topic_" + i,
    pairing_status: "SINGLE_SIDED",
    association_status: "UNRESOLVED",
    sides: {
      [role]: {
        role,
        source: {
          document_id: "synthetic",
          document_name: "synthetic.pdf",
          document_sha256: "a".repeat(64),
          role,
        },
        page_number: i + 1,
        page: {
          page_rotation_degrees: i === 2 ? 270 : 0,
          page_width_points: 600,
          page_height_points: 800,
        },
        context: {
          crop_bbox_pdf: [100, 100, 200, 200],
          limitations: [],
          layout_extent: "NOTE",
        },
        render: {
          pixel_width: 400,
          pixel_height: 400,
          pixel_origin: [400, 400],
          pixels_per_point_x: 4,
          pixels_per_point_y: 4,
        },
        capability_assessment: {
          native_text_available: i !== 2,
          ocr_likely_needed: i === 2,
          independent_ocr_verification: "REQUIRED_IF_OCR_USED",
          gemini_visual_useful: true,
          note_table_context: "NOTE",
          structural_semantic_v2_applicable: role === "structural",
          context_limitations: ["PARTIAL_NEIGHBOUR"],
        },
        concepts: ["synthetic"],
      },
    },
  };
});
export const job: Job = {
  job_id: "job-" + "a".repeat(24),
  sample_id: samples[1].sample_id,
  dataset_id: "oaks",
  status: "COMPLETED",
  stage: "FINISHED",
  created_at: 1,
};
export const side: ResultSide = {
  role: "structural",
  status: "COMPLETED",
  source: samples[1].sides.structural!.source,
  page: { page_number: 2 },
  tokens: [
    {
      token_id: "token-a",
      text: "Synthetic 15 psi.",
      polygon_pdf: [
        [100, 100],
        [200, 100],
        [200, 120],
        [100, 120],
      ],
      bbox_pdf: [100, 100, 200, 120],
      engine: "native_pdf_text",
    },
  ],
  native_token_ids: ["token-a"],
  primary_observations: [],
  secondary_observations: [],
  cached_stages: [],
  stages: [],
  evidence_v1: [
    {
      evidence_id: "e-a",
      kind: "synthetic",
      status: "FOUND",
      raw_value: "15",
      value: "15",
      unit: "psi",
      quote: "Synthetic 15 psi.",
      source_token_ids: ["token-a"],
    },
  ],
  semantic_v2: [],
  visual_proposals: [],
  unresolved_reasons: [],
};
