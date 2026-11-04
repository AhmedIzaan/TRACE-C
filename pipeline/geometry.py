"""Coordinates. Every box the pipeline stores is in the display frame: the page as a person sees it."""
import pymupdf


def to_display(page, rect):
    """Turn a box from the PDF's own frame into the displayed frame, which differs on rotated sheets."""
    turned = pymupdf.Rect(rect) * page.rotation_matrix
    turned.normalize()
    return turned


def center(box):
    return pymupdf.Point((box.x0 + box.x1) / 2, (box.y0 + box.y1) / 2)


def crop(page, display_box, dpi=300, pad=14, cache=None):
    """An image of one display-frame box. Pass a dict as cache to render each page only once."""
    cache = {} if cache is None else cache
    if (page.number, dpi) not in cache:
        cache[(page.number, dpi)] = page.get_pixmap(dpi=dpi)
    full = cache[(page.number, dpi)]
    scale = dpi / 72
    b = display_box
    area = pymupdf.IRect(int((b.x0 - pad) * scale), int((b.y0 - pad) * scale), int((b.x1 + pad) * scale), int((b.y1 + pad) * scale)) & full.irect
    part = pymupdf.Pixmap(full.colorspace, area)
    part.copy(full, area)
    return part


def from_box_2d(page, box_2d, pad=0):
    """A Gemini box [ymin, xmin, ymax, xmax] on 0-1000 to a display-frame rectangle."""
    y0, x0, y1, x1 = box_2d
    w, h = page.rect.width, page.rect.height
    return pymupdf.Rect(x0 * w / 1000 - pad, y0 * h / 1000 - pad, x1 * w / 1000 + pad, y1 * h / 1000 + pad)
