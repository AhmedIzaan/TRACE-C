"""PDF digital signatures, read with PyMuPDF only (T0.7, P9). Run once per file during extraction (step pages), so
agents never open the PDF: each signature field on a page becomes a `signature` region (see `jobs.step_pages`).

What PyMuPDF gives: whether a field is signed, the signer name and signing time the signature dictionary states
(/Name, /M), reason, location, the signature format, and which bytes the signature covers (/ByteRange), so we know
whether the file was changed after it was signed.
What it does NOT give: whether the signature is cryptographically valid (digest and certificate checks) or the
signer's name from the certificate. A signature that states no /Name has no signer here. Valid or broken needs a
library such as pyHanko; that is a separate decision (see TICKETS.md T0.7)."""
import re

import pymupdf

from .geometry import to_display

PDF_DATE = re.compile(r"^D:(\d{4})(\d{2})?(\d{2})?(\d{2})?(\d{2})?(\d{2})?(?:(Z)|([+-])(\d{2})'?(\d{2})?'?)?")


def pdf_date(text):
    """'D:20260512103000-04'00'' -> '2026-05-12T10:30:00-04:00'; a date with fewer parts keeps only those it has."""
    m = PDF_DATE.match(text or "")
    if not m:
        return None
    year, month, day, hour, minute, second, zulu, sign, zh, zm = m.groups()
    out = f"{year}-{month or '01'}-{day or '01'}"
    if hour:
        out += f"T{hour}:{minute or '00'}:{second or '00'}"
        out += "Z" if zulu else f"{sign}{zh}:{zm or '00'}" if sign else ""
    return out


def _value(doc, xref, key):
    kind, value = doc.xref_get_key(xref, key)
    return None if kind == "null" else value


def _signature_owner(doc, xref):
    """The xref (the widget or one of its parent fields) that holds /V, or None. Fields inherit /V from parents."""
    for _ in range(10):
        if _value(doc, xref, "V") is not None:
            return xref
        parent = _value(doc, xref, "Parent")
        if not parent:
            return None
        xref = int(parent.split()[0])
    return None


def _clean(text):
    return " ".join(text.split()) if text else None


def read(doc, file_size):
    """Every signature field drawn on a page of `doc`, signed or not, in page order:
    {page (1-based), box (display frame), field_name, signed, signer, date, reason, location, format, covered_to, file_size}.
    `covered_to` is the byte where the last signed range ends; the file was changed after signing if it is below
    `file_size` and no later signature covers the rest."""
    out = []
    for page in doc:
        for widget in page.widgets() or []:
            if widget.field_type != pymupdf.PDF_WIDGET_TYPE_SIGNATURE:
                continue
            owner = _signature_owner(doc, widget.xref)
            signed = bool(widget.is_signed)
            item = {"page": page.number + 1, "box": [round(v, 2) for v in to_display(page, widget.rect)],
                    "field_name": widget.field_name, "signed": signed, "signer": None, "date": None, "reason": None,
                    "location": None, "format": None, "covered_to": None, "file_size": file_size}
            if signed and owner is not None:
                item["signer"] = _clean(_value(doc, owner, "V/Name"))
                item["date"] = pdf_date(_value(doc, owner, "V/M"))
                item["reason"] = _clean(_value(doc, owner, "V/Reason"))
                item["location"] = _clean(_value(doc, owner, "V/Location"))
                item["format"] = (_value(doc, owner, "V/SubFilter") or "").lstrip("/") or None
                ranges = re.findall(r"\d+", _value(doc, owner, "V/ByteRange") or "")
                if len(ranges) >= 4:
                    item["covered_to"] = int(ranges[-2]) + int(ranges[-1])
            out.append(item)
    return out
