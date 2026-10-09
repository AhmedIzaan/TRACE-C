# TRACE-C Development Context and Next Steps

> Current direction (2026-10-10): develop structural evidence extraction independently
> using `src.pipeline.run_structural`. It needs one structural PDF and exports raw,
> proposed and confirmed evidence without comparison. Geotechnical guidance is opt-in;
> paired workflows remain available. This coding pass is untested at the user's
> request. See [the structural guide](structural_only_extraction.md).

> Latest validation (2026-10-09): coding commit `822a7e9` passes 326 regressions.
> The full frozen Oaks 20-crop run completes in 12m09s, matching 13/13 native facts
> and 0/9 OCR facts, with zero scoped false positives. Positive OCR recovery remains
> unmet. Details: [OCR reliability validation](ocr_reliability_validation_2026_10_09.md).

> Current testing policy (2026-10-09): Oaks has been exposed and is explicitly
> authorized for benchmark hardening/regression development. Its scores are not
> independent blind accuracy. Preserve historical frozen references/results;
> do not inspect San Gabriel or user-reserved `test_data` during this Oaks-only
> hardening pass. The root README records current implementation and test results.

> Current architecture clarification (2026-10-02)
>
> The core TRACE-C input is exactly one geotechnical report and one structural report
> for the same project. The structural design is cross-checked directionally against
> overlapping geotechnical recommendations. Folder classification and separation remain
> an optional fallback for mistakenly supplied project folders; the core pipeline runs
> only after exactly one report per role is confirmed. OCR benchmarking tests reading
> quality and does not require government professionals to label production documents.
> Later evidence evaluation may still use a small professionally reviewed sample.
>
> The historical requirements below are preserved for context. This clarification and
> the root README govern current implementation where they differ.


You are helping me develop my Final Year Project, **TRACE-C (Traceable Regulatory AI for Construction Evaluation and Compliance)**.

For now, do **not** try to build the full TRACE-C system. We are focusing only on the first subsystem:

# Document Evidence Extraction Engine

The long-term purpose of this engine is to extract traceable engineering evidence from heterogeneous construction documents, especially:

- Geotechnical reports
- Structural drawings
- Structural notes
- Foundation plans
- Tables
- Boring logs
- Addenda/revisions
- Supporting construction documents

The extracted evidence will later be consumed by TRACE-C's compliance and cross-document checking system, but **compliance checking is out of scope for now**.

---

# Important Architectural Decision

Originally, we referred to this subsystem as a "generalized OCR."

We have decided that this is inaccurate.

The subsystem should be treated as a:

**Document Evidence Extraction Engine**

OCR is only one component inside it.

The eventual pipeline should conceptually be:

```text
Input Documents
      |
      v
Document Ingestion
      |
      v
Page Analysis / Classification
      |
      +---------------------+
      |                     |
      v                     v
Native PDF Text          OCR Fallback
      |                     |
      +----------+----------+
                 |
                 v
          Layout Analysis
                 |
       +---------+---------+
       |         |         |
       v         v         v
     Text      Tables    Drawings
       |         |         |
       +---------+---------+
                 |
                 v
       Evidence Candidate Retrieval
                 |
                 v
       Semantic Evidence Extraction
                 |
                 v
            Validation
                 |
                 v
       Normalized Evidence Objects
                 |
                 v
           Evidence Store
```

The engine must eventually support both geotechnical reports and structural drawings using shared infrastructure where possible.

---

# Current Dataset

We currently have one real construction project dataset:

**San Gabriel River Center & Gardens Phase 2 Prefab Building**

The original dataset came as a ZIP, but we are keeping it **unzipped inside the repository locally**.

The dataset contains approximately:

- 14 PDFs
- 525 total pages
- Preliminary geotechnical engineering report
- Multiple geotechnical addenda / updates
- Density testing report
- Bid drawing set
- As-built drawing set
- Structural drawings
- Architectural/civil/MEP drawings
- Specifications
- Addenda / clarifications

This is our:

**Dataset 01 / development test project**

It is NOT enough by itself to prove generalization.

Later, we will test against construction documents from different:

- Engineering firms
- Geotechnical consultants
- Structural consultants
- Building types
- Jurisdictions
- Formatting conventions
- Digital/scanned document conditions

For now, however, all development/testing should focus on the San Gabriel dataset.

---

# Why This Dataset Is Useful

The project contains several evidence modalities:

## Geotechnical

Examples include:

- Allowable bearing pressure
- Minimum footing dimensions
- Foundation embedment recommendations
- Groundwater
- Soil classifications
- Boring logs
- SPT information
- Site class
- Seismic parameters
- Liquefaction
- Settlement
- Expansion index
- Compaction requirements
- Earthwork
- Infiltration testing
- Laboratory results
- Lateral earth pressure parameters

## Structural

Examples include:

- Foundation plans
- Foundation details
- Footings
- Columns
- Beams
- Slabs
- Structural notes
- Dimensions
- Grid locations
- Elevations
- Detail references
- Section references
- Reinforcement information
- Concrete information
- Design notes

The structural set contains sheets such as foundation plans and foundation details.

---

# Important Evidence Extraction Principle

Evidence extraction and compliance checking must remain separate.

Example:

The extraction engine should determine:

```text
Allowable bearing pressure = 2000 psf
Source = Geotechnical Report
Page = X
Source text = "..."
Bounding box = [...]
```

It should NOT determine whether 2000 psf is compliant with a regulation.

That happens later.

---

# Traceability Requirement

Every extracted piece of evidence must eventually preserve provenance.

At minimum:

- Project
- Document
- Document type
- Document version if known
- Page number
- Structural sheet number where relevant
- Evidence type
- Value
- Unit
- Exact/near-exact source text
- Bounding box if available
- Extraction method
- Status
- Confidence/validation information

TRACE-C should eventually be able to take an evidence object and point the reviewer directly back to its source location.

---

# Current Repository Structure

We deliberately chose NOT to start with a large enterprise-style repository.

Keep the repo simple.

Current desired structure:

```text
TRACE-C/
|
├── data/
│   └── san_gabriel/
│       └── [unzipped project documents]
|
├── src/
│   └── baseline_candidate_extractor.py
|
├── outputs/
|
├── README.md
└── requirements.txt
```

Do NOT introduce:

- Microservices
- Kubernetes
- Complex dependency injection
- Message queues
- Distributed architecture
- Multiple backend services
- Premature database infrastructure
- Large framework abstractions

unless they become genuinely necessary later.

We want a research/development codebase that is easy to understand and iterate on.

---

# Existing Script

There is currently one baseline Python script:

```text
src/extraction/baseline_candidate_extractor.py
```

It may still currently be named:

```text
baseline_extractor.py
```

If so, it is acceptable to rename it to:

```text
baseline_candidate_extractor.py
```

because that more accurately describes what it does.

---

# What the Existing Baseline Script Does

The current baseline DOES NOT perform final semantic evidence extraction.

It performs **evidence candidate retrieval**.

The script currently:

1. Accepts a directory, ZIP, or PDF.
2. Recursively discovers PDF files.
3. Generates a stable document ID/hash.
4. Reads every PDF using PyMuPDF.
5. Extracts native PDF text where available.
6. Iterates through individual pages.
7. Roughly classifies documents/pages as:
   - GEOTECHNICAL
   - STRUCTURAL_OR_DRAWING_SET
   - OTHER
8. Detects likely structural sheet numbers.
9. Measures native text availability.
10. Marks pages with insufficient native text as:
   `needs_ocr = true`
11. Searches text blocks for engineering evidence concepts using keyword/regex logic.
12. Extracts nearby engineering values and units where possible.
13. Preserves source bounding boxes.
14. Writes page-level and candidate-level outputs.

When previously tested against San Gabriel, it processed roughly:

- 14 PDFs
- 525 pages
- 27 pages flagged as needing OCR
- Approximately 872 evidence candidates

These numbers are baseline/debugging results and should not be treated as accuracy metrics.

---

# Existing Baseline Outputs

The baseline currently produces:

```text
page_inventory.csv
```

and:

```text
evidence_candidates.jsonl
```

## page_inventory.csv

This provides page-level metadata such as:

- Document
- Page
- Document/page type
- Sheet number
- Native text character count
- Whether OCR appears necessary

## evidence_candidates.jsonl

Each line contains an evidence candidate.

Conceptually:

```json
{
  "candidate_id": "...",
  "document_name": "...",
  "document_type": "GEOTECHNICAL",
  "page_number": 17,
  "sheet_number": null,
  "evidence_type": "allowable_bearing_pressure",
  "source_text": "An allowable net bearing capacity of 2,000 psf may be used...",
  "bbox": [100, 200, 500, 300],
  "extracted_values": [
    {
      "value": "2000",
      "unit": "psf"
    }
  ],
  "status": "CANDIDATE"
}
```

---

# Important Limitation of the Current Script

The current script uses regex/keyword retrieval.

Therefore, it does NOT necessarily understand whether the candidate actually contains valid engineering evidence.

For example:

```text
See Section 6 for allowable bearing capacity recommendations.
```

may currently be detected as an:

```text
allowable_bearing_pressure
```

candidate even though it contains no actual bearing-pressure value.

This is expected.

The current script is a:

**Candidate Retriever**

not the final:

**Evidence Extractor**

Do not remove this distinction.

---

# Existing Evidence Concepts

The current baseline searches for concepts including approximately:

## Geotechnical

```text
allowable_bearing_pressure
groundwater
site_class
settlement
footing_embedment
footing_width
liquefaction
expansion_index
compaction
soil_classification
```

## Structural

```text
foundation_plan
footing
slab
beam
column
design_load
concrete_strength
reinforcement
detail_reference
elevation
```

These are preliminary and may evolve.

---

# Current Goal

Our next development goal is to move from:

```text
candidate retrieval
```

toward:

```text
real normalized evidence extraction
```

while keeping the system understandable and modular.

Do NOT jump directly into structural computer vision or compliance checking.

Build incrementally.

---

# NEXT DEVELOPMENT PHASE

Implement the next version in small stages.

## Step 1 — Clean Up Existing Baseline

Review:

```text
src/extraction/baseline_candidate_extractor.py
```

Do not rewrite it unnecessarily.

First:

- Understand the existing code
- Improve naming/comments where needed
- Preserve current functionality
- Ensure paths are cross-platform
- Ensure failures on malformed PDFs do not crash the entire dataset run
- Keep output deterministic
- Keep the baseline simple

The baseline should remain usable as the first-pass retrieval system.

---

# Step 2 — Introduce a Formal Evidence Schema

Create a small file such as:

```text
src/evidence_models.py
```

Use Pydantic.

Start with a model similar to:

```python
from enum import Enum
from typing import Any
from pydantic import BaseModel


class EvidenceStatus(str, Enum):
    FOUND = "FOUND"
    AMBIGUOUS = "AMBIGUOUS"
    ABSTAIN = "ABSTAIN"


class BoundingBox(BaseModel):
    x0: float
    y0: float
    x1: float
    y1: float


class Evidence(BaseModel):
    evidence_id: str

    project_id: str

    document_id: str
    document_name: str
    document_type: str
    document_version: str | None = None

    page_number: int
    sheet_number: str | None = None

    evidence_type: str

    value: Any | None = None
    unit: str | None = None

    source_text: str | None = None
    bbox: BoundingBox | None = None

    extraction_method: str

    confidence: float | None = None

    status: EvidenceStatus
```

Feel free to make minor improvements if justified.

Do NOT overengineer the schema.

The purpose is to establish a single canonical evidence representation that both GEO and structural extractors can eventually produce.

---

# Step 3 — Implement OCR Fallback Interface

The baseline currently identifies pages that likely require OCR but does not actually OCR them.

Implement an OCR layer.

Create something simple such as:

```text
src/ocr.py
```

or:

```text
src/ocr/backend.py
```

The core idea should be an abstraction like:

```python
class OCRBackend:
    def extract(self, image):
        ...
```

We want to be able to replace the OCR implementation later.

Do NOT OCR every page.

Logic should remain approximately:

```text
Does reliable native PDF text exist?
        |
   +----+----+
   |         |
  YES       NO
   |         |
Native      OCR
text
```

OCR should initially only run on pages that the existing page inventory identifies as needing OCR.

Preserve:

- Text
- Bounding boxes where possible
- OCR source/method

If OCR dependencies become heavy, keep the backend optional and provide clear setup instructions.

---

# Step 4 — Build a First Semantic Evidence Extractor

Create a second stage that consumes:

```text
evidence_candidates.jsonl
```

and tries to turn strong candidates into actual evidence.

Potential filename:

```text
src/semantic_evidence_extractor.py
```

For the first implementation, support ONLY a small number of evidence types.

Start with approximately:

```text
allowable_bearing_pressure
minimum_footing_width
minimum_footing_embedment
groundwater_depth
site_class
settlement
expansion_index
soil_classification
compaction_requirement
structural_foundation_elevation
```

Do not try to extract every engineering concept immediately.

---

# Important Semantic Extraction Behavior

Input candidate:

```text
An allowable net bearing capacity of 2,000 psf may be used...
```

Desired normalized output:

```json
{
  "evidence_type": "allowable_bearing_pressure",
  "value": 2000,
  "unit": "psf",
  "source_text": "An allowable net bearing capacity of 2,000 psf may be used...",
  "status": "FOUND"
}
```

But input:

```text
See Section 6 for allowable bearing capacity recommendations.
```

should NOT become an invented numerical evidence object.

It should either:

- be ignored
- remain a candidate
- or return ABSTAIN

depending on the implementation.

Never fabricate missing values.

---

# Step 5 — Implement Basic Deterministic Validation

Before an extracted evidence object becomes trusted, validate simple things programmatically.

Examples:

For:

```text
allowable_bearing_pressure
```

check:

- Does the reported numerical value actually appear in the source text?
- Does the reported unit actually appear nearby?
- Is the unit reasonable for this evidence type?
- Is the page/source location available?
- Are there competing values in the same passage?

For:

```text
site_class
```

check that the extracted value is a plausible site classification.

For dimensions:

- normalize feet/inches carefully
- do not silently confuse `'` and `"`

The validator does NOT perform compliance checking.

It only checks whether the extraction appears grounded in the source.

---

# Step 6 — Produce Real Evidence Output

Create:

```text
outputs/san_gabriel/evidence.jsonl
```

Each line should be one normalized Evidence object.

Keep:

```text
evidence_candidates.jsonl
```

as a separate intermediate artifact.

The flow becomes:

```text
San Gabriel PDFs
        |
        v
baseline_candidate_extractor.py
        |
        v
evidence_candidates.jsonl
        |
        v
semantic_evidence_extractor.py
        |
        v
validation
        |
        v
evidence.jsonl
```

---

# Step 7 — Begin Ground-Truth Evaluation

We need to evaluate extraction scientifically.

Create an annotation format, perhaps:

```text
data/annotations/san_gabriel_ground_truth.jsonl
```

A ground-truth entry could look like:

```json
{
  "document_name": "...",
  "page_number": 17,
  "evidence_type": "allowable_bearing_pressure",
  "expected_value": 2000,
  "expected_unit": "psf",
  "expected_source_text": "..."
}
```

Do not annotate hundreds of examples yet.

Start with approximately:

**20–50 manually verified evidence items**

covering multiple evidence types.

Later we want metrics such as:

- Evidence retrieval recall
- Evidence precision
- Value accuracy
- Unit accuracy
- Citation/page accuracy

---

# Things NOT to Build Yet

Do NOT currently implement:

- Full compliance checking
- Building-code parsing
- Regulatory RAG
- PASS / FAIL logic
- Cross-document compliance rules
- Complex databases
- Reviewer frontend
- User authentication
- Workflow builder
- Agent orchestration
- Full structural drawing understanding
- Full boring-log extraction
- Production cloud deployment

Those will come later.

---

# Structural Drawings — Important Future Requirement

Although we are not fully solving structural drawings yet, design decisions must keep them in mind.

Structural evidence is spatial.

OCR alone will not be sufficient.

For example:

```text
Grid C-4
    |
 Column
    |
 Footing F3
    |
3'-0" x 3'-0"
```

The future engine must understand relationships between nearby text, dimensions, symbols and geometry.

Therefore:

- Preserve bounding boxes
- Preserve page dimensions
- Preserve sheet numbers
- Do not flatten everything permanently into plain text
- Keep the ability to render pages to images
- Keep extraction source coordinates

Eventually we may build:

```text
structural page
    |
high-resolution rendering
    |
text/layout detection
    |
spatial grouping
    |
multimodal reasoning
    |
structural evidence objects
```

But DO NOT implement the full version yet.

---

# Geotechnical Tables and Boring Logs — Future Requirement

Likewise, boring logs and engineering tables require specialized handling.

Examples:

```text
Depth | USCS | N-value
5 ft  | SM   | 12
10 ft | SW   | 28
```

The engine must eventually preserve the relationships between columns/rows.

OCR that simply returns:

```text
5
SM
12
10
SW
28
```

is not sufficient.

Future components may include:

```text
table extractor
boring_log_extractor
structural_spatial_extractor
```

but do not build these until the baseline evidence architecture works.

---

# Generalization Principle

Do not hard-code the software specifically to San Gabriel formatting.

San Gabriel is only our first test dataset.

Prefer semantic/configurable concepts over:

```text
if filename == "specific_san_gabriel_file.pdf"
```

or coordinates that only work for this project's template.

The system should eventually work across multiple consultants and drawing formats.

---

# Engineering Philosophy

Prefer:

- Small modules
- Explicit data structures
- Deterministic behavior where possible
- Evidence provenance
- Testability
- Easy debugging
- Human-readable intermediate outputs

Avoid:

- Hidden magic
- Huge scripts
- Premature abstractions
- Framework-heavy solutions
- Unnecessary dependencies
- Hallucinated extraction

If uncertain about evidence:

```text
ABSTAIN
```

is preferable to inventing a value.

---

# Immediate Task

Start by inspecting the existing repository and baseline extractor.

Then implement the next incremental version:

1. Clean up the baseline candidate extractor without changing its core purpose.
2. Add `evidence_models.py` with the initial Pydantic evidence schema.
3. Add an OCR fallback interface for pages with insufficient native text.
4. Build the first semantic extraction stage for a small set of evidence types.
5. Add deterministic validation.
6. Produce `evidence.jsonl`.
7. Add basic tests for the evidence models and at least a few extraction cases.
8. Update README with exact commands required to run the pipeline.

Before changing large amounts of code, inspect what already exists and reuse it.

Do not replace working code merely to create a more sophisticated architecture.

At the end, explain:

- what files were added;
- what files were modified;
- how the pipeline now works;
- how to install dependencies;
- exact commands to run it against `data/san_gabriel`;
- what currently works;
- what remains intentionally unsupported.

The goal of this iteration is not to solve all document understanding.

The goal is to move TRACE-C from:

**keyword-based evidence candidates**

to a small but properly structured:

**Document Evidence Extraction Engine MVP**.
