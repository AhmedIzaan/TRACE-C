"""Render the repository's OCR workflow poster with no optional OCR dependencies.

The layout is deliberately explicit so the whole workflow reads as a single poster.
Run from the repository root: python -m docs.diagrams.render_ocr_workflow
"""
from __future__ import annotations

from pathlib import Path
from xml.etree import ElementTree as ET

import pymupdf


ROOT = Path(__file__).resolve().parent
WIDTH, HEIGHT = 2000, 2980
PALETTE = {
    "done": ("#E7F5EC", "#237A4C"),
    "planned": ("#FFF3D6", "#AC7310"),
    "context": ("#EAF2FC", "#346899"),
    "review": ("#FDEBE8", "#B44133"),
}
SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)


def tag(name):
    return f"{{{SVG_NS}}}{name}"


def main() -> None:
    svg = ET.Element(tag("svg"), {
        "width": str(WIDTH), "height": str(HEIGHT),
        "viewBox": f"0 0 {WIDTH} {HEIGHT}", "role": "img",
        "aria-labelledby": "diagramTitle diagramDescription",
    })
    ET.SubElement(svg, tag("title"), {"id": "diagramTitle"}).text = "TRACE-C complete OCR engine workflow: Modules 1–10"
    ET.SubElement(svg, tag("desc"), {"id": "diagramDescription"}).text = (
        "Read top to bottom. Exactly one geotechnical and one structural report are confirmed. "
        "Reliable native PDF text bypasses OCR. Other pages are rendered, optionally tiled, "
        "read by PaddleOCR, and grouped into regions with optional table structure. "
        "docTR rereads low-confidence or high-value regions; failures can use Tesseract. "
        "Agreement retains primary readings; conflicts and low scores request review; "
        "failures abstain. Implemented Module 8 integrates artifacts, Module 9 extracts token-grounded "
        "explicit-text evidence without spatial inference. Module 10 has bounded evaluation tools, "
        "but full accuracy/calibration gates are unmet. Green modules 1–9 are implemented; amber Module 10 is in progress."
    )
    defs = ET.SubElement(svg, tag("defs"))
    for name, color in (("arrow", "#526276"), ("evalArrow", "#AC7310")):
        marker = ET.SubElement(defs, tag("marker"), {
            "id": name, "markerWidth": "10", "markerHeight": "10", "refX": "9", "refY": "5",
            "orient": "auto", "markerUnits": "userSpaceOnUse",
        })
        ET.SubElement(marker, tag("path"), {"d": "M0,0 L10,5 L0,10 Z", "fill": color})
    ET.SubElement(svg, tag("rect"), {"width": str(WIDTH), "height": str(HEIGHT), "fill": "#FFFFFF"})
    wires = ET.SubElement(svg, tag("g"), {"id": "connections"})
    nodes = ET.SubElement(svg, tag("g"), {"id": "stages"})

    def text(parent, x, y, value, size=22, color="#25364B", weight="400", anchor="start"):
        element = ET.SubElement(parent, tag("text"), {
            "x": str(x), "y": str(y), "fill": color, "font-size": str(size),
            "font-family": "DejaVu Sans, Arial, sans-serif", "font-weight": weight,
            "text-anchor": anchor,
        })
        element.text = value

    def box(identifier, x, y, width, height, title, lines, kind="done", size=22):
        fill, stroke = PALETTE[kind]
        group = ET.SubElement(nodes, tag("g"), {"id": identifier})
        attrs = {"x": str(x), "y": str(y), "width": str(width), "height": str(height),
                 "rx": "16", "fill": fill, "stroke": stroke, "stroke-width": "2"}
        if kind == "planned":
            attrs["stroke-dasharray"] = "9 5"
        ET.SubElement(group, tag("rect"), attrs)
        title_width = pymupdf.get_text_length(title, fontname="hebo", fontsize=24)
        title_size = min(24, 24 * (width - 44) / max(title_width * 1.08, 1))
        text(group, x + 22, y + 34, title, title_size, stroke, "700")
        for index, line in enumerate(lines):
            text(group, x + 22, y + 68 + index * 29, line, size)

    def decision(identifier, x, y, width, height, title, subtitle="", kind="done"):
        fill, stroke = PALETTE[kind]
        group = ET.SubElement(nodes, tag("g"), {"id": identifier})
        points = f"{x + width/2},{y} {x + width},{y + height/2} {x + width/2},{y + height} {x},{y + height/2}"
        ET.SubElement(group, tag("polygon"), {"points": points, "fill": fill,
                                            "stroke": stroke, "stroke-width": "2"})
        text(group, x + width / 2, y + height / 2 - (4 if subtitle else -7), title, 23, stroke, "700", "middle")
        if subtitle:
            text(group, x + width / 2, y + height / 2 + 25, subtitle, 20, anchor="middle")

    def edge(points, label="", label_position=None, planned=False):
        color = "#AC7310" if planned else "#526276"
        attrs = {"points": " ".join(f"{x},{y}" for x, y in points), "fill": "none",
                 "stroke": color, "stroke-width": "2.5", "stroke-linejoin": "round",
                 "marker-end": "url(#evalArrow)" if planned else "url(#arrow)"}
        if planned:
            attrs["stroke-dasharray"] = "8 6"
        ET.SubElement(wires, tag("polyline"), attrs)
        # Explicit arrowheads also survive SVG-to-PDF conversion (SVG markers do not).
        x, y = points[-1]
        previous_x, previous_y = points[-2]
        dx, dy = x - previous_x, y - previous_y
        length = (dx * dx + dy * dy) ** 0.5
        ux, uy = dx / length, dy / length
        tip = f"{x},{y}"
        left = f"{x - 12 * ux + 5 * uy},{y - 12 * uy - 5 * ux}"
        right = f"{x - 12 * ux - 5 * uy},{y - 12 * uy + 5 * ux}"
        ET.SubElement(wires, tag("polygon"), {"points": f"{tip} {left} {right}", "fill": color})
        if label and label_position:
            x, y = label_position
            text(wires, x, y, label, 19, color)

    # Heading and legend: status appears in words as well as color.
    text(nodes, 60, 64, "TRACE-C · COMPLETE OCR ENGINE WORKFLOW", 36, "#17344E", "700")
    text(nodes, 60, 103, "Read the main path from top to bottom. The right column evaluates and improves it.", 24)
    text(nodes, 60, 140, "Status: Module 10 · 05 October 2026 · evaluation tools available; full accuracy/calibration gates are NOT MET", 20, "#5C6B7C")
    for x, kind, label in ((60, "done", "IMPLEMENTED: M1–M9"), (620, "planned", "IN PROGRESS: M10"),
                           (1110, "review", "REVIEW / ABSTAIN"), (1560, "context", "INPUT / HANDOFF")):
        fill, stroke = PALETTE[kind]
        ET.SubElement(nodes, tag("rect"), {"x": str(x), "y": "166", "width": "20", "height": "20",
                                          "fill": fill, "stroke": stroke})
        text(nodes, x + 32, 183, label, 19, stroke, "700")

    box("geotech", 80, 225, 510, 106, "GEOTECHNICAL REPORT", ["Soil conditions and recommendations"], "context")
    box("structural", 700, 225, 630, 106, "STRUCTURAL REPORT / DRAWING SET", ["Design provisions for the same project"], "context")
    box("folderFallback", 1445, 225, 485, 164, "OPTIONAL FOLDER FALLBACK", ["Scan and classify project PDFs", "Identify exact duplicates", "Ambiguity requires pair selection"], "context", 20)
    box("confirmedPair", 350, 383, 760, 110, "CONFIRMED PAIR · EXISTING INGESTION", ["Exactly one report per role; preserve originals and source hashes"], "context", 20)
    edge([(335, 331), (335, 355), (570, 355), (570, 383)])
    edge([(1015, 331), (1015, 355), (890, 355), (890, 383)])
    edge([(1445, 350), (1370, 350), (1370, 438), (1110, 438)], "Confirmed pair", (1160, 422))

    decision("moduleOne", 400, 545, 710, 126, "M1 · Is native PDF text reliable?", "Per-page selection + contracts")
    edge([(755, 493), (755, 545)])
    box("nativeText", 60, 735, 310, 165, "REUSE NATIVE TEXT", ["Keep text and page locations", "Retain native source identity", "Raster OCR is unnecessary"], "context", 19)
    box("moduleThree", 450, 735, 880, 148, "M3 · RENDER AND PRESERVE LOCATIONS", ["300/400 DPI, rotation, blank-page checks and memory guards", "Hash-checked cache; map image pixels back to original PDF points"], size=21)
    edge([(400, 608), (215, 608), (215, 735)], "Yes", (282, 592))
    edge([(755, 671), (755, 735)], "No / incomplete", (775, 710))
    decision("largeSheet", 635, 930, 495, 94, "Large drawing sheet?", kind="context")
    edge([(885, 883), (885, 930)])
    box("moduleFour", 430, 1070, 415, 162, "M4 · PRIMARY OCR", ["PaddleOCR reads the page", "Text, polygons, orientation", "Real reading + detection scores", "Model/version provenance"], size=20)
    box("moduleFive", 905, 1070, 425, 162, "M5 · LARGE-SHEET OCR", ["Split into overlapping tiles", "Read each tile with M4", "Restore original page locations", "Merge border duplicates once"], size=20)
    edge([(760, 1000), (638, 1000), (638, 1070)], "No", (660, 1042))
    edge([(1005, 1000), (1115, 1000), (1115, 1070)], "Yes", (1060, 1042))
    box("moduleSix", 430, 1290, 900, 206, "M6 · UNDERSTAND REGIONS AND TABLE STRUCTURE", [
        "Group existing OCR tokens by position and engineering text", "Identify notes, schedules, title/revision blocks, plans and details",
        "Tables: optional PP-StructureV3 keeps rows, columns, spans and cell boxes",
        "Retain region IDs, polygons and source tokens; flag required unprocessed tables",
    ], size=20)
    edge([(638, 1232), (638, 1260), (715, 1260), (715, 1290)])
    edge([(1115, 1232), (1115, 1260), (1050, 1260), (1050, 1290)])
    decision("moduleSevenSelection", 530, 1550, 680, 122, "M7 · Need an independent reading?", "Low confidence / high value")
    edge([(870, 1496), (870, 1550)])
    box("secondaryRead", 430, 1730, 600, 155, "M7 · SECONDARY OCR + SPATIAL COMPARISON", [
        "docTR rereads only selected regions", "Tesseract fallback: only after failure / no text", "Align both readings by location; preserve both hypotheses",
    ], size=20)
    box("unchecked", 1070, 1730, 260, 155, "UNCHECKED", ["Region not selected", "Keep primary reading", "No second confirmation"], "context", 19)
    edge([(745, 1665), (745, 1730)], "Yes", (760, 1705))
    edge([(1150, 1600), (1250, 1600), (1250, 1730)], "No", (1265, 1655))
    decision("compare", 505, 1935, 545, 110, "Compare readings and confidence", "Keep numeric notation exact")
    edge([(745, 1885), (745, 1935)])
    box("keep", 430, 2110, 275, 162, "KEEP_PRIMARY", ["Exact normalized agreement", "Both meet score thresholds", "Retain original token IDs", "OCR decision, not evidence"], "context", 18)
    box("review", 742, 2110, 277, 162, "REVIEW", ["Different readings", "OR low-confidence agreement", "Preserve both interpretations", "No value chosen automatically"], "review", 18)
    box("abstain", 1056, 2110, 274, 162, "ABSTAIN", ["Failed or empty reading", "Log reason and source", "Keep failure visible", "Do not invent missing text"], "review", 18)
    edge([(610, 2015), (565, 2015), (565, 2110)], "Confirmed", (448, 2070))
    edge([(825, 2040), (880, 2040), (880, 2110)], "Conflict / low score", (705, 2081))
    edge([(1000, 1990), (1190, 1990), (1190, 2110)], "Failure / no text", (1090, 1974))

    box("moduleEight", 60, 2360, 1270, 153, "M8 · INTEGRATED PAIR PIPELINE AND TRACEABLE OCR ARTIFACTS", [
        "Connect native and OCR results to page inventory and existing candidate retrieval; preserve source methods",
        "Export ocr_page_inventory.csv, ocr_tokens.jsonl, ocr_review_queue.jsonl and ocr_run_summary.json",
        "Carry checked / unchecked / review / abstain status; keep successful work when another region fails",
    ], "done", 20)
    # Native and unchecked paths bypass only work they do not require.
    edge([(215, 900), (215, 2360)], "Native text", (78, 2295))
    edge([(1330, 1800), (1365, 1800), (1365, 2320), (1230, 2320), (1230, 2360)])
    for x in (565, 880, 1190):
        edge([(x, 2272), (x, 2360)])
    box("moduleNine", 60, 2570, 1270, 167, "M9 · IMPLEMENTED — EXPLICIT-TEXT EXTRACTION + LITERAL GROUNDING", [
        "Opt-in rules normalize exact values/units; retain literal quotes, token character spans, polygons and references",
        "Bearing, footing dimensions/elevations, compaction, site class/seismic data, concrete, reinforcement and slab notes",
        "One geotech/structural schema; unsafe or unsupported text abstains; no VLM, spatial inference or compliance decision",
    ], "done", 20)
    edge([(695, 2513), (695, 2570)], "Opt-in extraction", (712, 2550))
    box("groundedEvidence", 60, 2790, 645, 111, "GROUNDED EVIDENCE → PROFESSIONAL REVIEW", ["Compare overlapping structural provisions against geotechnical recommendations"], "context", 17)
    box("evidenceReview", 745, 2790, 585, 111, "AMBIGUOUS / UNSUPPORTED → REVIEW OR ABSTAIN", ["Retain citations and uncertainty; no unsupported evidence value"], "review", 17)
    edge([(380, 2737), (380, 2790)], "Grounding passes", (398, 2773))
    edge([(1020, 2737), (1020, 2790)], "Grounding fails / ambiguous", (825, 2773))

    # Parallel benchmark and final evaluation path; never imply M2 runs on every page.
    text(nodes, 1445, 563, "PARALLEL QUALITY / EVALUATION TRACK", 21, "#17344E", "700")
    box("moduleTwo", 1445, 650, 485, 300, "M2 · REAL-DOCUMENT BENCHMARK", [
        "Confirm source pairs and page hashes", "Native controls: known text + polygons",
        "OCR challenges: unknown text stays", "explicitly UNSCORED",
        "San Gabriel = development", "Oaks = evaluated frozen holdout", "Artificial test fixtures stay separate",
    ], size=20)
    edge([(1110, 470), (1395, 470), (1395, 800), (1445, 800)], "Evaluation inputs", (1140, 455), planned=True)
    box("moduleTen", 1445, 1090, 485, 400, "M10 · IN PROGRESS — GATES NOT MET", [
        "Frozen native-control crop evaluation", "CER/WER, polygon and critical sequences",
        "Confidence / abstention diagnostics", "Timing + process memory by report role",
        "Compare PaddleOCR and docTR", "Tesseract: unavailable locally",
        "Unknown OCR challenges: UNSCORED", "Independent evidence truth: missing",
        "No safe threshold recommendation", "Full accuracy/calibration still unproven",
    ], "planned", 20)
    edge([(1685, 950), (1685, 1090)], "Reference corpus", (1700, 1025), planned=True)
    edge([(1330, 2650), (1395, 2650), (1395, 1380), (1445, 1380)], "Predictions", (1340, 2618), planned=True)
    box("evaluationPolicy", 1445, 1570, 485, 158, "M10 · DEVELOPMENT → FINAL TEST", [
        "Improve settings on development only", "Freeze before evaluation; never tune", "Oaks exposed: new blind project needed",
    ], "planned", 20)
    edge([(1685, 1490), (1685, 1570)], planned=True)
    edge([(1930, 1649), (1970, 1649), (1970, 608), (1110, 608)], "Measured settings", (1570, 592), planned=True)
    box("provenance", 1445, 1875, 485, 245, "TRACEABILITY AT EVERY STAGE", [
        "Document ID, name and source hash", "Page / sheet and original PDF polygon",
        "Actual OCR scores; engine + models", "Render settings and crop/tile identity",
        "Input/configuration/model hashes", "Visible errors, uncertainty and review",
    ], "context", 20)
    box("scope", 1445, 2210, 485, 285, "HOW TO READ THE STATUS", [
        "M1–M9 code is implemented", "Real OCR checks are bounded smoke tests",
        "Table and Tesseract paths also have", "controlled conversion/fallback tests",
        "M9 checks explicit text, not geometry", "M10 tools exist; accuracy gates unmet",
        "Full-corpus accuracy is not yet proven",
    ], "context", 20)
    text(nodes, 60, 2940, "OCR observes text. Evidence extraction interprets it. Working professionals perform the engineering cross-check.", 23, "#17344E", "700")

    svg_path = ROOT / "ocr_engine_workflow.svg"
    ET.ElementTree(svg).write(svg_path, encoding="utf-8", xml_declaration=True)
    with pymupdf.open(svg_path) as image_document:
        pdf_bytes = image_document.convert_to_pdf()
    with pymupdf.open("pdf", pdf_bytes) as document:
        document.save(ROOT / "ocr_engine_workflow.pdf", no_new_id=True)
        document[0].get_pixmap(matrix=pymupdf.Matrix(1, 1), alpha=False).save(ROOT / "ocr_engine_workflow.png")
    print("Rendered SVG, PNG, and PDF in", ROOT)


if __name__ == "__main__":
    main()
