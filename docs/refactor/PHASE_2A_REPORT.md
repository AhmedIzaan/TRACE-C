# Phase 2A — durable OCR tile checkpoints

Implementation validated locally: 2026-10-10, Asia/Karachi. Branch:
`refactor/phase-2a-tile-checkpoints`. PR review, push and merge are pending; under
the owner's workflow the phase is not considered complete until merged.
**Phase 2B and Phase 2C have not started.**

## Safe baseline

The starting worktree was clean on `refactor/phase-1-diagnostics`, HEAD
`9d55e54d4335840e0698b64d1627bad0877a483b`. Phase 1 implementation was already committed
in `5fb3576`; the migration plan and Phase 0 baseline were committed in `9d55e54`.
No extra Phase 1 checkpoint commit was needed.

Read-only GitHub tip inspection and a fetch verified that PR #1 merged both commits
into `origin/main` at `96991f9d6da892952207f209988941cda665530d`. That exact merged
commit is the Phase 2A branch baseline. To comply with the latest instruction not
to modify main, the local `main` branch was left at
`caf5649064ac99c849bea174e652046cd9d134c3`; no checkout, pull or commit changed its tip.
The new branch has no upstream until an explicitly confirmed feature-branch push.

The migration plan, Phase 0/Phase 1 reports and all tracked frozen benchmark
references are unchanged from the merged baseline. Preserved document hashes:

| Document | SHA-256 |
| --- | --- |
| `REFACTOR_PLAN.md` | `21beeb4ad28de81104c532cefd9d176bf479d9c6c4c928a3d9c648caae8498ee` |
| `docs/refactor/PHASE_0_BASELINE.md` | `fc5879e6563ee64f55c3a9d8292e28752466eca92674dd5c04aa9f396e4490d6` |

## Exact files created or modified

Created:

- `tests/ocr/test_tile_checkpoints.py` — 27 controlled persistence, rejection,
  interruption/resume, seam and CLI/integration tests.
- `docs/refactor/PHASE_2A_REPORT.md` — this implementation report.

Modified:

- `src/ocr/checkpoints.py` — extend the existing `Checkpoints` store with optional
  tile context binding, durable writes, strict error classification and
  `TileCheckpointSession`; strengthen model hash caching and symlink checks.
- `src/ocr/run_tiled_paddleocr.py` — optional checkpoint session around existing
  tile/seam inference; page progress and interruption recording; standalone CLI
  tile persistence and `--resume-from` into a fresh destination.
- `src/ocr/integration.py` — enable tile persistence only for structural-only
  large-sheet processing and propagate checkpoint integrity failures.
- `src/ocr/stitching.py` — propagate `CheckpointError` instead of swallowing it as
  an ordinary seam reading failure. Existing stitching geometry, decisions and
  warning behavior for actual OCR errors are unchanged.
- `README.md` — current implementation status and report link.
- `docs/instructions/structural_only_extraction.md` — resume operation,
  checkpoint semantics and limitations.
- `docs/instructions/ocr_development_plan.md` — Phase 2A status and phase boundary.

No recognition backend, confidence/disagreement thresholds, tiling geometry,
semantic extraction, evidence verification, geotechnical extraction, comparison,
dependency file, frozen reference or existing test was modified. Integrated paired
processing does not enable the new tile session. Its existing shared checkpoint
store receives stronger durable-write/integrity checks, not extraction changes.

New checkpoint files are runtime artifacts under
`<structural-output>/ocr_stages/checkpoints/tiles/`, or
`<standalone-tiled-output>/checkpoints/`. No real document outputs were generated or
existing benchmark outputs overwritten. Tests and manual measurements used
artificial PDFs in disposable temporary directories. Local logs/measurement scripts
and results are under `/tmp/trace_c_phase2a_*`, outside the commit.

## Persistence and integrity contract

The existing `Checkpoints` JSON envelope (`body` and SHA-256) remains the storage
format. Optional `context` adds the tile binding without replacing the page/region
system. A raw tile checkpoint contains the original serialized `OCRPageResult`,
including tokens, confidence, coordinates, engine/model provenance, warnings and
elapsed time when present. It is committed before proceeding to another tile.

Writes use a temporary file in the destination directory, flush and fsync the file,
atomically replace the final entry, and fsync its directory. Newly created directory
entries are fsynced through their parents. A failed write stops further inference.
Temporary files are cleaned up; previous resume outputs are never overwritten.

Reuse checks:

- Original PDF SHA-256 and identity/context; current source bytes must match render
  metadata, including after an independently regenerated render of changed input.
- Render ID, source hash, pixel dimensions/hash, DPI, renderer/version, blank/usable
  state and exact PDF-to-pixel transform metadata.
- Complete planned tile geometry, tile configuration, per-tile ID/image hash,
  offsets, dimensions and blank flag. Existing image/PNG geometry validation still
  runs before reuse. Existing selected-box scope is bound without adding routing.
- Backend engine version, model names/version, backend configuration/runtime,
  existing OCR-source code hashes and store policy/runtime bindings.
- Weight-file hashes in configured model roots; added supported weight extensions
  and ctime in the existing hash-cache key prevent a same-size/restored-mtime edit
  from inheriting an old cached digest.
- Envelope digest and schema/flags, reconstructable result/token contracts,
  source/engine/model/tile provenance and token coordinates.

Corrupt/incompatible checkpoints raise `CheckpointError` and stop the run. They
are never silently accepted or treated as confidence/seam warnings. Missing tile
files are safe cache misses: only those tiles are reprocessed. Failed inference is
saved as non-reusable and retried. Successful empty or partial observations are
reusable without changing their original review/warning status.

A bound page journal records `INCOMPLETE`, `INTERRUPTED` or `COMPLETE`, the planned
tile count, completed/failed/deferred tile IDs, completed seam IDs, merge completion
and an error class when available. Its `reusable` flag permits validating the
journal, not skipping page processing. Journals never confirm evidence. A completed
journal means processing finished; page readings can still require review.

The current deterministic seam grouping, original-pixel rereads and deduplication
run after all available raw tile results are assembled in their original order.
Seam reread results are themselves checkpointed through the same store/proxy;
existing seam interpretation is rerun. Thus an interruption during seam inference
can reuse every completed primary tile and previously completed seam reread.
Restored tile results are copied durably into the fresh destination before further
work, supporting a second interruption and resume from that new destination.

## Tests and compatibility

Baseline before implementation:

```bash
PYTHONDONTWRITEBYTECODE=1 projenv/bin/python -m unittest discover -s tests -q
```

**358 tests passed in 14.035 seconds.**

Final full suite:

```bash
PYTHONDONTWRITEBYTECODE=1 /usr/bin/time -f 'wall_seconds=%e peak_rss_kib=%M' \
  projenv/bin/python -m unittest discover -s tests -q
```

**385 tests passed in 19.923 seconds, exit 0: all 358 pre-existing tests and all
27 new checkpoint tests.** Whole process wall time: 21.07 seconds; peak RSS:
356,508 KiB. An earlier full pass completed 380 tests before five additional tests
were added. Focused final checkpoint suite: 27 passing in 4.483 seconds.

Initial new-test failures exposed tuple-versus-JSON-array equality on restored
tokens, which was fixed using serialized equality. Two artificial test assumptions
were corrected: render DPI must be a supported 400 rather than 200/600, and the
existing candidate filename is `evidence_candidates.jsonl`. No failed test was
bypassed and no confidence/evidence decision was relaxed.

Required cases covered:

- Interrupt after N completed tiles, resume without repeating those tile calls,
  and compare full page/tile/token objects plus all four legacy output bytes.
- Repeated interruptions with reuse carried forward to a fresh destination.
- Crash between raw tile commit and journal update; committed inference survives.
- Complete cached replay performs zero tile inference calls.
- Failed/missing tile checkpoints retry only the affected tiles; partial readings
  preserve warnings/review status.
- Source bytes and newly rendered changed source, render configuration, tile
  geometry, selection, policy, code, runtime, engine/model and weight changes are
  rejected.
- Corrupt/malformed raw results, rehashed incorrect provenance, symlinked stores,
  overlapping resume destinations, fsync/replace failure and cleanup.
- Seam-stage interruption preserves stitching parent IDs; corrupt seam checkpoints
  propagate a run error; complete seam replay performs no inference.
- Standalone CLI and structural-only integrated resume paths, with exact integrated
  token/candidate/review output and primary-provenance parity.

An independent check loaded the original tiled runner directly from merged Phase 1
commit `96991f9`, then ran it and the new checkpoint-enabled runner on identical
sources/caches/settings. All result fields and **all four legacy artifacts** were
byte-identical for each of two fixtures: an ordinary six-tile case (six tokens) and
a seam-repair six-tile case (one stitched token with parent provenance). This check
covers the original implementation, not merely the optional hook being disabled.

Existing full-suite structural diagnostics, native extraction, comparison and
integrity tests continue to pass. No real model initialization, model download,
provider request, cloud inference or dependency installation occurred. The known
Oaks 0/6 OCR recovery result is unchanged; no new recovery measurement is claimed.

## Controlled time and resource measurements

Five runs per mode on the artificial six-tile PDF, with warm raster/tile caches and
near-instant test-double inference. Values are medians. Measurement excludes
backend/store construction and uses tracemalloc for Python allocations; it does
not measure model/native-library memory per mode.

| Mode | Wall seconds | CPU seconds | Peak Python bytes | Tile inference calls |
| --- | ---: | ---: | ---: | ---: |
| Without tile checkpoints | 0.021340 | 0.021216 | 1,079,372 | 6 |
| Fresh durable checkpoints | 0.112114 | 0.080144 | 1,091,006 | 6 |
| Complete tile resume | 0.128816 | 0.095428 | 1,094,052 | 0 |

The final fixture store contains seven JSON files (six tiles and one journal),
70,110 bytes total. The parity/measurement process took 2.27 seconds wall time and
70,100 KiB peak RSS. Persistence adds about 91 ms on this small local fixture;
validation/recopying makes complete resume slower than near-instant mocked inference.
These results show saved inference calls, not production speedup or a <=10%
overhead guarantee. Large-sheet/model/GPU runtime and memory remain unmeasured.

## Operation, limitations and next review

Use the existing structural CLI's `--resume-from` with a fresh output and identical
settings/source/cache. The standalone tiled CLI now has the same fresh-destination
resume option. Preserve original render/model caches. The Python tiled API retains
its previous behavior when `checkpoints` is omitted. Standalone `--overwrite` does
not delete durable checkpoint directories; use a fresh output instead.

- Durability assumes local filesystem atomic-replace/fsync support and one writer
  per destination. No concurrent-writer coordination or power-loss hardware test
  was performed. Controlled interruptions test application recovery, not physical
  disk failure guarantees.
- The in-flight inference that has not committed cannot be recovered. A hard kill
  can leave a conservatively incomplete journal; committed tile envelopes remain
  authoritative. Whole-page checkpoints remain the preferred lazy path when the
  existing page result is already complete and valid.
- Source/code/runtime/model binding is deliberately strict. Phase 1 checkpoints
  cannot be resumed after these OCR code changes; start a fresh run. Old frozen
  inference and diagnostic artifacts were not rewritten to evade code bindings.
- Models still initialize before partial-page inference reuse. Hash validation,
  JSON reconstruction, fsync and copying incur work; full-page in-memory assembly,
  tile generation and seam merging are not streamed or redesigned.
- SHA-256 checks detect corruption and mismatches, but are not signatures against
  a hostile coordinated rewrite of all inputs/envelopes. Result contracts still
  reject invalid provenance/geometry after rehashing.
- Page keys use document filename/page within a bound store. A multi-document
  standalone manifest with colliding filenames/pages is conservatively rejected;
  integrated structural-only input contains exactly one document.
- No fresh real Oaks sheet inference, reserved `test_data`, private-project review,
  blind benchmark, geotechnical guidance or cloud/Gemini work was performed.
- No region-routing or context/condition assembly changes are included. No greater
  fact recovery, independent OCR accuracy or production GPU parity is asserted.

Review this implementation and its tests before confirming a push. The PR should
use base `main`, compare `refactor/phase-2a-tile-checkpoints`; do not merge
automatically. After owner review and merge, Phase 2B can be considered only with
separate authorization. Its proposed focus is bounded region routing and explicit
uncovered areas while preserving these checkpoint bindings. Phase 2C remains a
separate context-assembly branch and approval.
