# Outputs cleanup — 9 October 2026

The user requested removal of unnecessary clutter before the small benchmark work.
No material files were permanently deleted. Sixteen older/redundant run directories
were moved from `outputs/` to ignored `.cache/output_archive_2026_10_09/`:

```text
module3_verification
module4_repro_a
module4_repro_b
module4_smoke_geotech
module5_structural_tiles
module6_geotech_smoke
module7_geotech_smoke
module7_geotech_repro_a
module7_geotech_repro_b
module7_structural_input
module7_structural_smoke
module8_san_gabriel_smoke
module8_san_gabriel_verified
san_gabriel
san_gabriel_pipeline
oaks_stairway_overlook
```

Three verified-empty directories were removed with `rmdir`: `module4_smoke_structural`,
`module5_structural_ocr` and `module6_title_smoke`. They contained no recoverable data
and can be recreated if needed. There were no recursive deletions.

The archive manifest is `.cache/output_archive_2026_10_09/manifest.json`. These moves
reduce clutter but do not free significant disk space. Model caches, shared render/
region/tile caches, both canonical paired outputs, final module outputs, the newer
Module 3 verification, all system-testing results and recoverable checkpoints were
left in place. No source PDFs, benchmark references, reserved `test_data` or
user-owned VLM context were modified.

Historical documentation and archived JSON can contain original absolute paths.
Restore a needed directory to its original `outputs/NAME` **only if that destination
does not exist**, before replaying such artifacts. Do not overwrite a newer run.
Restoration is a normal filesystem move, for example:

```bash
# First verify that outputs/module4_repro_a does not already exist.
mv .cache/output_archive_2026_10_09/module4_repro_a outputs/module4_repro_a
```

Do not empty this archive automatically or delete caches to “speed up” testing.
Permanent deletion of material historical artifacts needs a separately checked
scope. New benchmark output is grouped under `outputs/benchmarks/`; avoid creating
another collection of unrelated top-level smoke directories.
