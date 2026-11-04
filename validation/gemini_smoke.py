"""Check Gemini on real sheets: read a detail, read a stacked fraction, and find views.

Usage: python gemini_smoke.py <Plans.pdf> <output_dir>
The key is loaded from ../.env and never printed. Each request is sent once, without retries.
"""
import os
import sys
import time
from pathlib import Path

import pymupdf
from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel

MODELS = ["gemini-3.5-flash-lite", "gemini-3.6-flash"]
DETAIL_TRUTH = ["TYP FOOTING DETAIL", "1'-2\"", "4-#6 CONT T&B", "#4 AT 9\" OC T&B", "1\" = 1'-0\""]
FRACTION_TRUTH = "9'-2 1/4\""
EXPECTED_VIEWS = {"1", "2", "3", "4", "5", "6", "7", "8"}
DETAIL_PROMPT = (
    "This is a crop from a structural drawing. List every dimension, rebar callout, title and scale "
    "exactly as drawn. Use null rather than guessing."
)
FRACTION_PROMPT = "Read the dimension in the center of this crop exactly. Write stacked fractions like 2 1/4."
VIEW_PROMPT = (
    "This is a structural detail sheet. Find each numbered detail, including its drawing, labels and "
    "number bubble. Exclude the title block. Give each number, its title or null, and its bounding box "
    "as box_2d [ymin, xmin, ymax, xmax], normalized to 0-1000."
)


class Texts(BaseModel):
    values: list[str | None]


class View(BaseModel):
    number: str
    title: str | None
    box_2d: list[int]


class Views(BaseModel):
    views: list[View]


def clean(text):
    """Treat curly quotes, spacing and case as equal when comparing with the labels."""
    return " ".join((text or "").replace("”", '"').replace("″", '"').replace("’", "'").replace("′", "'").upper().split())


def png(pixmap):
    return types.Part.from_bytes(data=pixmap.tobytes("png"), mime_type="image/png")


def crop(page, rect, dpi):
    """Render as displayed, then cut by display coordinates."""
    scale = dpi / 72
    full = page.get_pixmap(dpi=dpi)
    box = pymupdf.IRect(int(rect.x0 * scale), int(rect.y0 * scale), int(rect.x1 * scale), int(rect.y1 * scale)) & full.irect
    part = pymupdf.Pixmap(full.colorspace, box)
    part.copy(full, box)
    return part


def ask(client, model, image, prompt, schema, key):
    start = time.time()
    try:
        response = client.models.generate_content(
            model=model,
            contents=[image, prompt],
            config=types.GenerateContentConfig(response_mime_type="application/json", response_schema=schema),
        )
    except Exception as error:
        print("  ERROR:", str(error).replace(key, "[key]")[:240])
        return None
    usage = response.usage_metadata
    print(f"  {time.time() - start:.1f}s, tokens in {usage.prompt_token_count}, out {usage.candidates_token_count}")
    return response.parsed


def main():
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        print("No GEMINI_API_KEY found")
        return 1
    doc = pymupdf.open(sys.argv[1])
    out = Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)

    sheet = doc[33]
    detail = crop(sheet, pymupdf.Rect(1248, 80, 1792, 600), 250)
    detail.save(out / "smoke_detail.png")
    page9 = doc[8]
    hit = page9.search_for("9'-21")[0] * page9.rotation_matrix
    hit.normalize()
    fraction = crop(page9, hit + (-40, -30, 40, 30), 300)
    fraction.save(out / "smoke_fraction.png")
    whole = sheet.get_pixmap(dpi=85)

    client = genai.Client(api_key=key)
    print("key accepted; models visible:", len(list(client.models.list())))
    for model in MODELS:
        print(f"\n=== {model}")
        print("detail crop:")
        result = ask(client, model, png(detail), DETAIL_PROMPT, Texts, key)
        if result:
            got = [clean(v) for v in result.values]
            print("  read:", result.values)
            print("  missed:", [t for t in DETAIL_TRUTH if not any(clean(t) in g for g in got)])
        print("fraction crop:")
        result = ask(client, model, png(fraction), FRACTION_PROMPT, Texts, key)
        if result:
            print("  read:", result.values, "| correct:", any(clean(FRACTION_TRUTH) in clean(v) for v in result.values))
        print("view finding:")
        result = ask(client, model, png(whole), VIEW_PROMPT, Views, key)
        if result:
            numbers = {v.number.strip() for v in result.views}
            print("  found:", sorted(numbers), "| missing:", sorted(EXPECTED_VIEWS - numbers), "| extra:", sorted(numbers - EXPECTED_VIEWS))
            overlay = sheet.get_pixmap(dpi=45)
            page = pymupdf.open()
            canvas = page.new_page(width=overlay.width, height=overlay.height)
            canvas.insert_image(canvas.rect, pixmap=overlay)
            for view in result.views:
                y0, x0, y1, x1 = view.box_2d
                box = pymupdf.Rect(x0 * overlay.width / 1000, y0 * overlay.height / 1000, x1 * overlay.width / 1000, y1 * overlay.height / 1000)
                canvas.draw_rect(box, color=(1, 0, 0), width=1.2)
                canvas.insert_text((box.x0 + 2, box.y0 + 12), view.number, fontsize=11, color=(1, 0, 0))
            canvas.get_pixmap().save(out / f"smoke_views_{model}.png")
        time.sleep(4)
    return 0


if __name__ == "__main__":
    sys.exit(main())
