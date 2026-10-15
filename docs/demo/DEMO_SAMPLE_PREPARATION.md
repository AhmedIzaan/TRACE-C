# Automatic local demo samples

The prep step reuses completed comparison inventories and automatically selects native
PDF blocks. Users do not draw rectangles. A shared topic is a retrieval aid, never a
verified structural/geotechnical match. No model inference or network call occurs.

## Sources and preparation cost

Built-in datasets are the exact exposed Oaks and San Gabriel development pairs recorded
in `src/demo/samples.py`. Their full SHA-256 identities must match historical pair
manifests. Reserved `test_data`, unknown source variants and symlinked paths are rejected.
The script does not open other dataset PDFs or change previous runs. It needs completed
`outputs/oaks_pair` and `outputs/san_gabriel_pair` inventories. If those are missing, it
stops; it does not silently OCR an entire PDF.

Default maximum: five topic samples per dataset, up to two PNGs each, 300 DPI, four
million pixels/eight million bytes per PNG, 18-point padding. Native block lookup,
source hashing and independent rerendering are local CPU/disk work; OCR calls are zero.
Preparation may omit large, non-native, duplicate or unsupported geometry and records
those exclusions. Fewer usable pairs than the limit is a valid result.

From the repository root:

```bash
projenv/bin/python scripts/prepare_demo_samples.py --dataset oaks
projenv/bin/python scripts/prepare_demo_samples.py --dataset san-gabriel
# Alternatively, prepare both into the default fresh destination:
projenv/bin/python scripts/prepare_demo_samples.py --all
projenv/bin/python scripts/prepare_demo_samples.py --validate
```

Existing destinations are never overwritten. For a second campaign, select a fresh
`--output outputs/demo_samples_campaign_02`; configure the API with that same root.
Do not delete an old campaign to bypass integrity errors. All images, source text,
manifests and local review reports remain ignored runtime outputs.

## Selection and validation

Existing engineering-topic groups are prioritized, with value-bearing candidates first.
Selection matches each original candidate's text and geometry to exactly one original
native PDF block. Legacy unrotated coordinates are transformed only after checking
native block identity; newer rotated coordinates retain their declared frame. The
result is always original-document `ROTATED_PAGE_POINTS`, with page rotation and
pixel transforms retained. Padding is clipped to the page before rendering, never
used to repair an invalid observation.

Each side records original candidate/token IDs, source/crop geometry, PNG hash and
size, renderer metadata and selection rationale. IDs are deterministic. Alternative
candidate IDs and absent sides remain explicit. Partial source blocks are not turned
into complete requirements. No placeholder image is created for a missing side.

Independent validation reopens the authoritative source, checks its hash/page/rotation,
reconstructs native tokens, checks original candidate references and fully contained
anchor geometry, then rerenders into a temporary fresh directory and compares PNG
hashes and renderer metadata. Code, input-inventory and source bindings prevent stale
reuse. The JSON hash is an integrity checksum, not a digital signature.

Open `outputs/demo_samples/<dataset>/review.html` locally to review both images and
citations. Source identity, geometry and image integrity are separate from visual
legibility and engineering applicability. Native block containment can be checked
mechanically; actual visual interpretation and pairing retain HUMAN_REVIEW_REQUIRED.
White/empty crops fail independent rendering checks. Scope remains unresolved even
when both images are legible.

## Manifest and extraction limits

`TRACE_C_DEMO_SAMPLES_V1` contains sources, configuration/code/input bindings, samples
and exclusions. Each sample has a topic, deterministic ID, per-side metadata and
CANDIDATE_PAIR, MULTIPLE_CANDIDATES or SINGLE_SIDED status. Never VERIFIED_MATCH.

This MVP supports fresh bounded native-text extraction and existing evidence rules.
Raster-only text is not OCR-processed by this adapter. OCR/model capabilities are
explicitly absent rather than substituted with unrelated saved results. Structural
semantic v2 is optional; geotechnical v2 remains unsupported. Extending bounded OCR
requires separately tested reader/scheduler integration, not a full-document fallback.

Current local campaign: `outputs/demo_samples_20261015_v3/`. Its `review.html` files
provide both previews and provenance. See the validation report for identified topic
false positives, missing sides and clipped surrounding context. Earlier campaigns
remain preserved; do not use their incompatible bindings as current results.
