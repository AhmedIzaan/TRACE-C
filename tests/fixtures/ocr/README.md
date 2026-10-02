# Controlled OCR notation fixtures

These JSONL records are artificial unit-test inputs for OCR character fidelity. They
are not extracted from project PDFs, are not part of the real-document benchmark, and
must never enter evidence candidates or geotechnical-to-structural comparisons.

Each record supplies an exact string plus expected normalized numbers and units. Future
OCR tests may render these strings with controlled fonts, sizes, rotations, and image
degradation. Results from these fixtures must be reported separately from performance
on real documents.
