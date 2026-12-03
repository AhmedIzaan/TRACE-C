"""Background jobs, run by the RQ worker. Each job row records its status, step, progress and a
summary per step (counts, seconds, notes) so a reviewer can see what was done and what was not."""
import os
import time
import traceback

import pymupdf
from redis import Redis
from rq import Queue
from sqlalchemy import delete, insert, select, update

from pipeline import (agents, doctype, fact_read, grounding, ingest, intake, region_read, report_structure, sheet_read,
                      sheet_structure, signatures)

from . import activity, antivirus, budget, config, decisions, demo_replay, demo_samples, slots, states, storage
from .context import Context
from .db import Session, use_jurisdiction
from .models import Block, Document, Fact, Finding, Job, Link, LlmCall, Page, Project, Region, Section, Sheet, Statement, SubmittedFile, Version, now


def enqueue(job):
    # The worker needs the jurisdiction before it can read the job row (row-level security), so it travels with the id.
    Queue(job.kind, connection=Redis.from_url(config.REDIS_URL)).enqueue(f"app.jobs.run_{job.kind}", job.id, job.jurisdiction_id,
                                                                         job_timeout=6 * 3600)


def _update(session, job, **fields):
    for key, value in fields.items():
        setattr(job, key, value)
    session.commit()


def _run(job_id, jurisdiction_id, body):
    """Run `body` as the jurisdiction the job belongs to. The jurisdiction is set before any session opens; a job that
    is not in that jurisdiction is not found (row-level security)."""
    with use_jurisdiction(jurisdiction_id), Session() as session:
        job = session.scalars(select(Job).where(Job.id == job_id)).one()

        def log(event, **payload):    # the system's entry for this job, saved with the job's own state change
            version = session.get(Version, job.version_id)
            file = session.get(SubmittedFile, job.file_id) if job.file_id else None
            activity.record(session, None, event, project_id=job.project_id, version_id=job.version_id, target=("job", job.id),
                            payload={"kind": job.kind, "version": version.number, **({"file": activity.clip(file.name)} if file else {}), **payload})

        if job.kind == "extraction":      # an intake job per file would only add noise
            log("extraction.started", steps=job.steps)
        _update(session, job, status="running", started_at=now(), progress=0.0)
        try:
            body(session, job)
            if job.kind == "intake":
                log("intake.finished", status=session.get(SubmittedFile, job.file_id).status)
            else:
                log("extraction.finished", steps=job.steps, gemini_calls=job.gemini_calls)
                project = session.get(Project, job.project_id)
                if project.state == "processing":        # a submitted application is ready for staff (T3.6)
                    states.move(session, None, project, "intake")
            _update(session, job, status="done", progress=1.0, step=None, finished_at=now())
        except Exception as error:
            session.rollback()
            message = str(error) if isinstance(error, budget.BudgetReached) else "".join(traceback.format_exception_only(error)).strip()     # the budget message is for people: no class name
            log(f"{job.kind}.failed", error=activity.clip(message, 300))
            _update(session, job, status="failed", error=message, finished_at=now())
            raise


def run_intake(job_id, jurisdiction_id):
    """Deeper checks on one stored file: text layer, page sizes, bookmarks, sheet numbers, seals."""
    def body(session, job):
        file = session.get(SubmittedFile, job.file_id)
        _update(session, job, step="Reading file")
        data = storage.get(file.object_key)
        doc, digest, first = intake.open_upload(data, file.name, config.MAX_UPLOAD_MB)
        first += antivirus.checks(data)               # D11: a virus scan when ClamAV is configured
        if file.object_key.startswith("incoming/"):
            # A direct upload (T3.4): the cheap checks run here, not in the request; then it is filed under its content like any upload.
            incoming, file.sha256, file.size = file.object_key, digest, len(data)
            if intake.status(first) == "blocked":
                file.checks, file.status, file.object_key = first, "blocked", None
                storage.delete(incoming)
                session.commit()
                return
            key = storage.file_key(digest)
            if not storage.exists(key):
                storage.copy(incoming, key)
            file.object_key = key
            session.commit()
            storage.delete(incoming)
        _update(session, job, step="Checking pages", progress=0.3)
        info = intake.profile(doc)
        slot = slots.find(slots.slots_for(session, session.get(Project, file.project_id)), file.slot)
        checks = [c for c in file.checks if c["level"] == "blocked"] + intake.file_checks(doc, (slot or {}).get("kind"), info)
        file.info, file.pages, file.checks, file.status = info, info["pages"], checks, intake.status(checks)
        session.commit()
    _run(job_id, jurisdiction_id, body)


def preview_key(file, number):
    """Previews are stored by file content, so versions that share a file share its previews."""
    return f"previews/{file.sha256}/{number}.jpg"


def step_pages(session, job, project, share):
    """Step 1: pages, text blocks, OCR, previews. Replaces any earlier pages of the version."""
    files = stored_files(session, job.version_id)
    total = sum(f.pages or 0 for f in files) or 1
    session.execute(delete(Page).where(Page.version_id == job.version_id))
    session.commit()
    done, start = 0, time.time()
    summary = {"files": len(files), "pages": 0, "ocr_full": 0, "ocr_words": 0,
               "ocr_dropped_lines": 0, "unread_areas": 0, "pages_with_unread": 0, "blocks": 0, "pages_with_notes": 0, "ocr_available": ingest.ocr_available(),
               "signature_fields": 0, "signatures": 0}
    for file in files:
        data = storage.get(file.object_key)
        doc = pymupdf.open(stream=data, filetype="pdf")
        # Bookmarks (level, title, 1-based page) are kept for steps 2-4.
        file.info = {**(file.info or {}), "outline": [[lvl, " ".join(title.split()), pg] for lvl, title, pg in doc.get_toc()]}
        page_ids = {}
        for result in ingest.read_document(doc):
            key = preview_key(file, result["number"])
            if storage.exists(key):   # same file content as before: reuse its preview
                shown = pymupdf.Pixmap(storage.get(key))
                width, height = shown.width, shown.height
            else:
                jpg, width, height = ingest.preview(doc[result["number"] - 1])
                storage.put(key, jpg, "image/jpeg")
            page = Page(project_id=project.id, version_id=job.version_id, file_id=file.id, number=result["number"], width=result["width"],
                        height=result["height"], rotation=result["rotation"], pdf_words=result["pdf_words"],
                        ocr=result["ocr"], ocr_words=result["ocr_words"], image_cover=result["image_cover"],
                        preview_key=key, preview_width=width, preview_height=height, text=result["text"],
                        notes=result["notes"], unread=result["unread"])
            session.add(page)
            session.flush()
            page_ids[result["number"]] = page.id
            if result["blocks"]:
                session.execute(insert(Block), [
                    {"project_id": project.id, "version_id": job.version_id, "page_id": page.id, "number": b["number"], "source": b["source"],
                     "text": b["text"], "x0": b["box"][0], "y0": b["box"][1], "x1": b["box"][2], "y1": b["box"][3],
                     "size": b["size"], "lines": b["lines"]} for b in result["blocks"]])
            done += 1
            summary["pages"] += 1
            summary["ocr_full"] += result["ocr"] == "full"
            summary["unread_areas"] += len(result["unread"])
            summary["pages_with_unread"] += bool(result["unread"])
            summary["ocr_words"] += result["ocr_words"]
            summary["ocr_dropped_lines"] += result["ocr_dropped_lines"]
            summary["blocks"] += len(result["blocks"])
            summary["pages_with_notes"] += bool(result["notes"])
            job.step = f"Pages, text and OCR: {file.name} page {result['number']} of {len(doc)}"
            job.progress = share[0] + (share[1] - share[0]) * done / total
            session.commit()
        # PDF digital signatures (agents read these as regions, never the PDF): one region per signature field on a page.
        for sig in signatures.read(doc, len(data)):
            session.add(Region(project_id=project.id, version_id=job.version_id, page_id=page_ids[sig["page"]], kind="signature",
                               box=sig["box"], label=sig["signer"] or sig["field_name"] or "signature",
                               info={k: v for k, v in sig.items() if k not in ("page", "box")}, step="pages"))
            summary["signatures"] += sig["signed"]
            summary["signature_fields"] += 1
        session.commit()
    summary["seconds"] = round(time.time() - start)
    return summary


def stored_files(session, version_id):
    """The files of one version that were stored (not blocked), in upload order."""
    return session.scalars(select(SubmittedFile).where(SubmittedFile.version_id == version_id, SubmittedFile.object_key.is_not(None),
                                                       SubmittedFile.status != "blocked").order_by(SubmittedFile.uploaded_at)).all()


def load_pages(session, file):
    """A file's stored pages as the plain dicts the structure steps read (step 1 output)."""
    pages = session.scalars(select(Page).where(Page.file_id == file.id).order_by(Page.number)).all()
    blocks = {}
    for b in session.scalars(select(Block).join(Page).where(Page.file_id == file.id).order_by(Block.number)):
        blocks.setdefault(b.page_id, []).append({"source": b.source, "lines": b.lines})
    return [{"id": p.id, "number": p.number, "width": p.width, "height": p.height, "ocr": p.ocr,
             "blocks": blocks.get(p.id, [])} for p in pages]


def step_documents(session, job, project, share):
    """Step 2: documents in each file (drawing set, report) and the parts of each report."""
    session.execute(delete(Document).where(Document.version_id == job.version_id))
    summary = {"documents": 0, "kinds": {}, "parts": 0, "flags": 0}
    project_slots = slots.slots_for(session, project)
    for file in stored_files(session, job.version_id):
        for found in doctype.documents(load_pages(session, file), slots.find(project_slots, file.slot)):
            doc = Document(project_id=project.id, version_id=job.version_id, file_id=file.id, **found)
            session.add(doc)
            session.flush()
            session.execute(update(Page).where(Page.file_id == file.id, Page.number >= doc.first_page,
                                               Page.number <= doc.last_page).values(document_id=doc.id))
            summary["documents"] += 1
            summary["kinds"][doc.kind] = summary["kinds"].get(doc.kind, 0) + 1
            summary["parts"] += len(found["info"].get("parts", []))
            summary["flags"] += len(found["flags"])
    session.commit()
    return summary


def _gemini(job, step):
    """The vision reader when switched on (GEMINI_VISION=1 and the key file mounted), else None.
    With GEMINI_OFFLINE=1 it answers only from the cache (no key, no calls) and counts what it could not answer.
    Every ask is logged to llm_calls (own short session, so a failing step does not lose the rows); real API
    requests wait on the Redis limit shared by all workers (config.GEMINI_RPM)."""
    if os.environ.get("GEMINI_VISION") != "1":
        return None
    return _model_for(job.jurisdiction_id, job.project_id, job.version_id, step, job_id=job.id)


def _model_for(jurisdiction_id, project_id, version_id, step, *, job_id=None, timeout_ms=None, before_request=None):
    from pipeline.gemini import Gemini
    from pipeline.ratelimit import RateLimiter

    def log(record):   # called from the Gemini worker threads, which do not inherit the contextvar
        with use_jurisdiction(jurisdiction_id), Session() as session:
            session.add(LlmCall(project_id=project_id, version_id=version_id, job_id=job_id, step=step, **{**record, "label": record["label"][:200]}))
            session.commit()
    return Gemini(offline=os.environ.get("GEMINI_OFFLINE") == "1", on_call=log, timeout_ms=timeout_ms, before_request=before_request,
                  limiter=RateLimiter(Redis.from_url(config.REDIS_URL), config.GEMINI_RPM))


def step_sheets(session, job, project, share):
    """Step 3: each drawing sheet's number, title and seal; cross-references; notes; report citations."""
    for model in (Sheet, Link, Statement, Region):
        query = delete(model).where(model.version_id == job.version_id)
        if model in (Statement, Region, Link):
            query = query.where(model.step == "sheets")
        session.execute(query)
    session.execute(delete(Block).where(Block.version_id == job.version_id, Block.source == "image"))
    docs = session.scalars(select(Document).where(Document.version_id == job.version_id)).all()
    gemini = _gemini(job, "sheets")
    reports = [{"key": d.id, "firm": d.firm, "date": d.date, "number": d.number, "kind": d.kind}
               for d in docs if d.kind != "drawing_set"]
    summary = {"sheets": 0, "confidence": {}, "flagged": 0, "references": 0, "resolved": 0, "notes": 0,
               "inferred_notes": 0, "citations": 0, "cited_found": 0, "seals": 0}
    for file in stored_files(session, job.version_id):
        sets = [d for d in docs if d.file_id == file.id and d.kind == "drawing_set"]
        if not sets:
            continue
        all_pages = load_pages(session, file)
        outline = (file.info or {}).get("outline") or []
        pdf = pymupdf.open(stream=storage.get(file.object_key), filetype="pdf") if gemini else None
        for doc in sets:
            pages = [p for p in all_pages if doc.first_page <= p["number"] <= doc.last_page]
            ids = {p["number"]: p["id"] for p in pages}
            reads, read_flags = {}, {}
            if gemini:  # Gemini reads every sheet once (cached; pipeline/sheet_read.py); its text wins over OCR where both read.
                pdf_pages = {p["number"]: pdf[p["number"] - 1] for p in pages}
                our = {p["number"]: [l for b in p["blocks"] if b["source"] != "ocr" for l in b["lines"]] for p in pages}

                def tick(n, total, what):
                    job.step = f"Sheets: {what} {n}/{total} on {file.name}"
                    job.progress = share[0] + (share[1] - share[0]) * (0.5 * n / max(total, 1) if what == "sheet reads"
                                                                         else 0.5 + 0.45 * n / max(total, 1))
                    session.commit()
                answers = gemini.map(lambda p: sheet_read.read_sheet(gemini, pdf_pages[p["number"]], p, our[p["number"]], tag=file.name),
                                     pages, done=lambda n, t: tick(n, t, "sheet reads"))
                for p, ans in zip(pages, answers):
                    lines = our[p["number"]]
                    if not ans:
                        continue
                    read_flags[p["number"]] = sheet_read.check(ans, p, lines)
                    reads[p["number"]] = ans
                    p["blocks"] = sheet_read.merge_blocks(p["blocks"], ans)
                summary["sheets_read"] = summary.get("sheets_read", 0) + len(reads)
            found_seals = {p["number"]: sheet_structure.seals(p) for p in pages}
            # A high-resolution re-read of each notes and table region (structure only); then sheets,
            # references and notes from Gemini, grounded on our text and checked against the set.
            region_reads, tables = {}, []
            if reads:
                todo = [(p, r) for p in pages for r in reads.get(p["number"], {}).get("regions", [])
                        if r["kind"] in ("notes", "table") and r["box"]]
                got_all = gemini.map(lambda pr: region_read.read_region(gemini, pdf_pages[pr[0]["number"]], pr[0], pr[1],
                                                                         grounding.page_lines(pr[0]), tag=file.name),
                                     todo, done=lambda n, t: tick(n, t, "region reads"))
                for (p, r), got in zip(todo, got_all):
                    if not got:
                        continue
                    if r["kind"] == "table":
                        r["table"] = grounding.table(p, got)
                        tables.append(r["table"])
                    else:
                        r["notes_read"] = sum(len(g["notes"]) for g in got["groups"])
                        region_reads.setdefault(p["number"], []).append((r, got))
                summary["region_reads"] = summary.get("region_reads", 0) + len(todo)
            index = grounding.index_rows(tables, [a["title_block"]["sheet_number"] for a in reads.values()])
            sheet_list = grounding.sheets(reads, pages, outline, index)
            refs = grounding.references(reads, pages, sheet_list, list(index))
            missed = grounding.missed_references(pages, refs)
            for s in sheet_list:
                ans = reads.get(s["page"])
                if ans:
                    s["flags"] += read_flags[s["page"]]
                    s["sources"]["read"].update(summary=ans["summary"], title_block=ans["title_block"], seals=ans.get("seals", []))
                if missed.get(s["page"]):
                    m = missed[s["page"]]
                    s["flags"].append(f"possible missed references ({len(m)}): " + "; ".join(m[:3]))
            for s in sheet_list:
                session.add(Sheet(project_id=project.id, version_id=job.version_id, page_id=ids[s["page"]], document_id=doc.id, number=s["number"],
                                  title=s["title"], number_box=s["number_box"], title_box=s["title_box"],
                                  sources=s["sources"], confidence=s["confidence"], flags=s["flags"]))
                summary["sheets"] += 1
                summary["confidence"][s["confidence"]] = summary["confidence"].get(s["confidence"], 0) + 1
                summary["flagged"] += bool(s["flags"])
            for p in pages:
                for seal in found_seals[p["number"]]:
                    session.add(Region(project_id=project.id, version_id=job.version_id, page_id=p["id"], kind="seal", box=seal["box"],
                                       label="seal", info={"found_by": "ring letters", "chars": seal["chars"]}, step="sheets"))
                    summary["seals"] += 1
                ans = reads.get(p["number"])
                for r in (ans or {}).get("regions", []):
                    if r["kind"] == "seal" and found_seals[p["number"]]:
                        continue  # the seal found from its ring letters has the exact box
                    session.add(Region(project_id=project.id, version_id=job.version_id, page_id=p["id"], kind=r["kind"], box=r["box"],
                                       label=r["label"] or r["title"] or r["kind"],
                                       info={"found_by": "sheet read", "title": r["title"], "scale": r["scale"],
                                             "description": r["description"], "checks": r.get("checks", {}),
                                             **({"table": r["table"]} if r.get("table") else {}),
                                             **({"notes_read": r["notes_read"]} if "notes_read" in r else {})},
                                       step="sheets"))
                    summary["regions"] = summary.get("regions", 0) + 1
                    summary["views"] = summary.get("views", 0) + (r["kind"] == "view")
                    summary["seals"] += r["kind"] == "seal"
                if ans and ans["title_block"]["seal"] and not found_seals[p["number"]]                         and not any(r["kind"] == "seal" for r in ans["regions"]):
                    session.add(Region(project_id=project.id, version_id=job.version_id, page_id=p["id"], kind="seal", box=None, label="seal",
                                       info={"found_by": "sheet read title block"}, step="sheets"))
                    summary["seals"] += 1
                if ans and ans["missing_text"]:
                    session.execute(insert(Block), [
                        {"project_id": project.id, "version_id": job.version_id, "page_id": p["id"], "number": 10000 + i, "source": "image",
                         "text": b["text"], "x0": b["box"][0], "y0": b["box"][1], "x1": b["box"][2], "y1": b["box"][3],
                         "size": b["size"], "lines": b["lines"]} for i, b in enumerate(sheet_read.image_blocks(ans))])
                    summary["image_lines"] = summary.get("image_lines", 0) + len(ans["missing_text"])
            for r in refs:
                session.add(Link(project_id=project.id, version_id=job.version_id, kind="reference", page_id=ids[r["page"]], box=r["box"], text=r["text"],
                                 target={"sheet": r["sheet"], "detail": r["detail"]},
                                 to_page_id=ids.get(r["to_page"]), resolved=r["resolved"], info=r["info"],
                                 step="sheets"))
                summary["references"] += 1
                summary["resolved"] += r["resolved"]
            numbers = [s["number"] for s in sheet_list]
            notes = [n for p in pages for n in grounding.notes(p, region_reads.get(p["number"], []), numbers)]
            for p in pages:
                m = grounding.missed_notes(p, region_reads.get(p["number"], []), notes)
                summary["possible_missed_notes"] = summary.get("possible_missed_notes", 0) + len(m)
            for n in notes:
                session.add(Statement(project_id=project.id, version_id=job.version_id, page_id=ids[n["page"]], document_id=doc.id, kind="note",
                                      heading=n["heading"], number=n["number"], text=n["text"], box=n["box"],
                                      info=n["info"],
                                      step="sheets"))
                summary["notes"] += 1
                summary["inferred_notes"] += bool(n.get("inferred"))
            for c in sheet_structure.citations(sheet_structure.cited_paragraphs(pages, notes), reports):
                session.add(Link(project_id=project.id, version_id=job.version_id, kind="cites", page_id=ids[c["page"]], box=c["box"], text=c["text"],
                                 target=c["target"], to_document_id=c["to_report"], resolved=c["resolved"], step="sheets"))
                summary["citations"] += 1
                summary["cited_found"] += c["resolved"]
    summary["gemini_cache_misses"] = gemini.misses if gemini else 0
    summary["gemini_asks"] = gemini.asks if gemini else 0
    session.commit()
    return summary


# Steps of the extraction job, in order (docs/archive/PHASE_A_SPEC.md §4). Later steps are added here as they are built.
def step_reports(session, job, project, share):
    """Step 4: each report's sections (numbered or styled headings) and the other reports it cites."""
    session.execute(delete(Section).where(Section.version_id == job.version_id))
    session.execute(delete(Link).where(Link.version_id == job.version_id, Link.step == "reports"))
    docs = session.scalars(select(Document).where(Document.version_id == job.version_id)).all()
    summary = {"reports": 0, "sections": 0, "citations": 0, "cited_found": 0}
    for file in stored_files(session, job.version_id):
        reports = [d for d in docs if d.file_id == file.id and d.kind != "drawing_set"]
        if not reports:
            continue
        all_pages = load_pages(session, file)
        for doc in reports:
            pages = [p for p in all_pages if doc.first_page <= p["number"] <= doc.last_page]
            ids = {p["number"]: p["id"] for p in pages}
            secs = report_structure.sections(pages, (doc.info or {}).get("parts") or [])
            parents = []   # (level, Section) of the open headings
            for i, s in enumerate(secs):
                while parents and parents[-1][0] >= s["level"]:
                    parents.pop()
                row = Section(project_id=project.id, version_id=job.version_id, document_id=doc.id, parent_id=parents[-1][1].id if parents else None,
                              order=i, level=s["level"], number=s["number"], title=s["title"], page_id=ids[s["page"]],
                              last_page_id=ids[s["last_page"]], box=s["box"], source="heading")
                session.add(row)
                session.flush()
                parents.append((s["level"], row))
            others = [{"key": d.id, "firm": d.firm, "date": d.date, "number": d.number, "kind": d.kind}
                      for d in docs if d.kind != "drawing_set" and d.id != doc.id]
            for c in report_structure.citations(pages, secs, others):
                if doc.date and c["target"].get("date") == doc.date:
                    continue   # the report's own title and date in its reference list: not a citation
                session.add(Link(project_id=project.id, version_id=job.version_id, kind="cites", page_id=ids[c["page"]], box=c["box"], text=c["text"],
                                 target=c["target"], to_document_id=c["to_report"], resolved=c["resolved"], step="reports"))
                summary["citations"] += 1
                summary["cited_found"] += c["resolved"]
            summary["reports"] += 1
            summary["sections"] += len(secs)
    session.commit()
    return summary


def step_facts(session, job, project, share):
    """Step 5: design values from drawing notes and tables and from report pages, each with the exact text
    that states it (Gemini reads, rules check: pipeline/fact_read.py)."""
    session.execute(delete(Fact).where(Fact.version_id == job.version_id))
    gemini = _gemini(job, "facts")
    summary = {"calls": 0, "facts": 0, "ok": 0, "failed_calls": 0, "checks": {}}
    if not gemini:
        summary["note"] = "Gemini is off (GEMINI_VISION=1 and the key are needed); no facts read."
        session.commit()
        return summary
    docs = session.scalars(select(Document).where(Document.version_id == job.version_id)).all()
    jobs_ = []   # (document, batch of units)
    for file in stored_files(session, job.version_id):
        mine = [d for d in docs if d.file_id == file.id]
        if not mine:
            continue
        all_pages = load_pages(session, file)
        number = {p["id"]: p["number"] for p in all_pages}
        for i, doc in enumerate(mine):
            if doc.kind == "drawing_set":
                notes = [{"id": s.id, "page": number[s.page_id], "heading": s.heading, "number": s.number, "text": s.text,
                          "box": s.box}
                         for s in session.scalars(select(Statement).where(Statement.document_id == doc.id, Statement.kind == "note"))]
                tables = [{"id": r.id, "page": number[r.page_id], "box": r.box, **r.info["table"]}
                          for r in session.scalars(select(Region).join(Page).where(Region.version_id == job.version_id,
                                                                                    Page.file_id == file.id))
                          if (r.info or {}).get("table")]
                notes.sort(key=lambda n: (n["page"], (n["box"] or [0, 0])[1], (n["box"] or [0])[0]))
                tables.sort(key=lambda t: t["page"])
                u = fact_read.drawing_units(notes, tables)
                u = [{**x, "id": f"d{i}{x['id']}"} for x in u]
            else:
                pages = [p for p in all_pages if doc.first_page <= p["number"] <= doc.last_page]
                u = fact_read.report_units(pages, (doc.info or {}).get("parts") or [], f"r{i}")
            ids = {p["number"]: p["id"] for p in all_pages}
            for x in u:
                x["doc"], x["page_id"] = doc.id, ids[x["page"]]
            jobs_ += [(doc, b) for b in fact_read.batches(u)]
    summary["calls"] = len(jobs_)
    tick = lambda n, total: _update(session, job, progress=share[0] + (share[1] - share[0]) * n / max(total, 1))
    answers = gemini.map(lambda j: fact_read.read(gemini, j[1], f"{j[0].kind} {j[1][0]['id']}"), jobs_, tick)
    facts = []
    for (doc, batch), ans in zip(jobs_, answers):
        if ans is None:
            summary["failed_calls"] += 1
            continue
        by_id = {u["id"]: u for u in batch}   # ids are unique within a document, not across files
        for raw in ans:
            f = fact_read.check(raw, batch)
            u = by_id.get(raw["unit_id"])
            if not u or "page" not in f:
                summary["checks"]["unit_id"] = summary["checks"].get("unit_id", 0) + 1
                continue
            facts.append({**f, "doc": u["doc"], "page_id": u["page_id"]})
    facts = fact_read.dedupe(facts)
    summary["gemini_cache_misses"] = gemini.misses
    summary["gemini_asks"] = gemini.asks
    for f in facts:
        session.add(Fact(project_id=project.id, version_id=job.version_id, document_id=f["doc"], page_id=f["page_id"], topic=f["topic"],
                         value_text=f["value_text"], value_num=f["value_num"], unit=f["unit"], condition=f["condition"],
                         quote=f["quote"], box=f["box"], source=f["kind"], ok=f["ok"],
                         info={"printed": f["printed"], "checks": f["checks"], "ref": f["ref"]}, step="facts"))
        summary["facts"] += 1
        summary["ok"] += f["ok"]
        for k in f["checks"]:
            summary["checks"][k] = summary["checks"].get(k, 0) + 1
    session.commit()
    return summary


def run_agent(session, project_id, version_id, agent_id, step_run_id=None):
    """Run one registered agent on a version and store its findings (the same for the extraction job's agents step and a workflow step).
    The agent's earlier findings for the version are replaced in one transaction, so running it again never duplicates a finding.
    A finding without evidence is dropped (docs/AGENTS.md rule 3); two with one fingerprint become one.
    Returns {"version", "findings", "dropped_no_evidence"}; an agent that raises propagates (the caller decides what a failure means)."""
    agent = agents.REGISTRY[agent_id]()
    found = agent.run(Context(session, version_id), {})
    return _store_findings(session, project_id, version_id, agent_id, agent.version, agent.discipline, found, step_run_id)


def run_custom_check(session, run, step, node):
    from . import custom_checks, workflow
    from .models import StepRun

    def before_request():
        if os.environ.get("GEMINI_VISION") != "1":
            raise ValueError("Custom AI checks require model access (GEMINI_VISION=1) or an offline cache entry.")
        budget.check_before_run(session)

    data, evidence = custom_checks.collect(session, run.project_id, run.version_id, node["reads"])
    model = _model_for(run.jurisdiction_id, run.project_id, run.version_id, "custom_check", timeout_ms=45000,
                       before_request=before_request)
    found = custom_checks.evaluate(model, node, run.version_id, data, evidence)
    workflow._lock(session, run)
    current = session.get(StepRun, step.id, populate_existing=True, with_for_update=True)
    if current.status != "running":
        return {"findings": 0}
    return _store_findings(session, run.project_id, run.version_id, node["id"], custom_checks.revision(node),
                           "building", found, step.id, commit=False)


def collect_findings(found):
    """The findings an agent would store: those without evidence dropped, those with one fingerprint merged. Returns ({fingerprint:
    finding}, dropped). Shared by `_store_findings` and the side-effect-free workflow test (T11.5)."""
    rows, dropped = {}, 0
    for f in found:
        if not f.evidence:
            dropped += 1
        elif f.fingerprint in rows:
            rows[f.fingerprint].evidence += [e for e in f.evidence if e not in rows[f.fingerprint].evidence]
        else:
            rows[f.fingerprint] = f
    return rows, dropped


def _store_findings(session, project_id, version_id, agent_id, version, discipline, found, step_run_id, *, commit=True):
    rows, dropped = collect_findings(found)
    session.execute(delete(Finding).where(Finding.version_id == version_id, Finding.agent == agent_id))
    made = decisions.latest(session, project_id)       # a person's decision on a finding stays when the agent runs again (T6.2)
    for fingerprint, f in rows.items():
        session.add(Finding(project_id=project_id, version_id=version_id, agent=agent_id, agent_version=version,
                            kind=f.kind, severity=f.severity, discipline=f.discipline or discipline, sentence=f.sentence,
                            evidence=f.evidence, code_ref=f.code_ref, fingerprint=fingerprint, group_key=f.group_key, info=f.info,
                            step_run_id=step_run_id, status=decisions.status_for(made, agent_id, fingerprint)))
    if commit:
        session.commit()
    return {"version": version, "findings": len(rows), "dropped_no_evidence": dropped}


def step_agents(session, job, project, share):
    """Step 6: run every registered agent on the version and store its findings. An agent that fails keeps its old findings and is
    named under `errors`."""
    from . import workflow, workflow_conditions

    summary = {"agents": {}, "findings": 0, "dropped_no_evidence": 0, "errors": {}}
    _, setting = workflow.configured(session, project)
    graph = setting.get("graph")
    skipped = {}
    if graph:
        outcomes = workflow_conditions.outcomes(session, project, graph)
        gates = workflow_conditions.targets(graph)
        if outcomes:
            summary["conditions"] = outcomes
        skipped = {node["agent"]: gates[node["id"]] for node in graph["nodes"]
                   if node["type"] == "agent" and node["id"] in gates and outcomes[gates[node["id"]]]["outcome"] == "not_matched"}
    if skipped:
        summary["skipped_checks"] = skipped
    for agent_id in sorted(agents.REGISTRY):
        if agent_id in skipped:
            continue
        try:
            done = run_agent(session, project.id, job.version_id, agent_id)
        except Exception as error:
            session.rollback()
            summary["errors"][agent_id] = "".join(traceback.format_exception_only(error)).strip()
            continue
        summary["agents"][agent_id] = done
        summary["findings"] += done["findings"]
        summary["dropped_no_evidence"] += done["dropped_no_evidence"]
    activity.record(session, None, "agents.run", project_id=project.id, version_id=job.version_id, target=("job", job.id),
                    payload={"agents": {a: v["findings"] for a, v in summary["agents"].items()}, "findings": summary["findings"],
                             "failed_agents": sorted(summary["errors"]), **({"skipped_checks": skipped} if skipped else {})})
    session.commit()
    return summary


STEPS = [("pages", "Pages, text and OCR", step_pages),
         ("documents", "Documents and parts", step_documents),
         ("sheets", "Sheets, references and notes", step_sheets),
         ("reports", "Report sections and citations", step_reports),
         ("facts", "Design values (facts)", step_facts),
         ("agents", "Checks (agents)", step_agents)]


STEP_KEYS = [key for key, _, _ in STEPS]


def unfinished_steps(job):
    """The steps a failed run did not finish, in order: those it was asked for (all, when it was asked for none) that have no result in its summary (T4.1). `pages` is added in front when a later
    step needs it and the run did not get that far."""
    asked = [k for k in STEP_KEYS if not job.steps or k in job.steps]
    return [k for k in asked if k not in (job.summary or {})]
MODEL_STEPS = {"sheets", "facts"}          # the steps that send pages to the model provider (the rest read PDFs and run rule code)


def _demo_pause(session, job):
    """Seconds this extraction waits in all (T10.8): `config.DEMO_PROCESSING_SECONDS` when every file of the version is a demo sample, whose
    answers all come from the cache in moments, so a demo application takes about as long as a real one. 0 otherwise."""
    files = stored_files(session, job.version_id)
    if not config.DEMO_PROCESSING_SECONDS or not files or not all(demo_samples.is_sample(f.sha256) for f in files):
        return 0
    return config.DEMO_PROCESSING_SECONDS


def run_extraction(job_id, jurisdiction_id):
    """Run the asked steps in order (all when none were asked). Each step replaces only its own rows,
    so a later step can be rerun without repeating OCR."""
    def body(session, job):
        project = session.get(Project, job.project_id)
        chosen = [s for s in STEPS if not job.steps or s[0] in job.steps]
        summary = {}
        pause = _demo_pause(session, job) / len(chosen)
        # The demo's sample shortcut (T10.8): exactly a set of sample files -> the stored results of steps 1-5 for them (app/demo_replay.py).
        snapshot = None if job.steps else demo_replay.find(stored_files(session, job.version_id))
        copied = demo_replay.replay(session, job, project, stored_files(session, job.version_id), snapshot) if snapshot else {}
        for n, (key, label, step) in enumerate(chosen):
            if key in copied:
                _update(session, job, step=label, progress=(n + 1) / len(chosen))
                summary[key] = copied[key]
            else:
                if key in MODEL_STEPS and os.environ.get("GEMINI_VISION") == "1" and os.environ.get("GEMINI_OFFLINE") != "1":
                    budget.check_before_run(session)          # G3: the county's monthly model calls; a cache-only or model-free run is never held
                _update(session, job, step=label)
                summary[key] = step(session, job, project, (n / len(chosen), (n + 1) / len(chosen)))
            job.summary = dict(summary)
            session.commit()
            if pause:
                time.sleep(pause)
    _run(job_id, jurisdiction_id, body)
