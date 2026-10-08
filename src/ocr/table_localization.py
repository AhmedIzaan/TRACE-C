"""Conservative ruled-grid localization, independent of prose table references."""
import pymupdf as fitz

from .regions import LayoutDetection, RegionSource


def ruled_table_detections(image_path, context):
    """Require intersecting multiple rows AND columns; no semantic inference.

    Optional OpenCV is used only for geometry. Absence is explicit at the caller;
    models are never downloaded and table values are never guessed from pixels.
    """
    import cv2
    import numpy as np
    pix = fitz.Pixmap(str(image_path))
    scale = min(1., 2400 / max(pix.width, pix.height))
    if scale < 1:
        pix = fitz.Pixmap(pix, round(pix.width * scale), round(pix.height * scale))
    image = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    gray = cv2.cvtColor(image[:, :, :3], cv2.COLOR_RGB2GRAY)
    ink = cv2.threshold(gray, 190, 255, cv2.THRESH_BINARY_INV)[1]
    horizontal = cv2.morphologyEx(ink, cv2.MORPH_OPEN,
                                 cv2.getStructuringElement(cv2.MORPH_RECT, (max(25, pix.width // 45), 1)))
    vertical = cv2.morphologyEx(ink, cv2.MORPH_OPEN,
                               cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(25, pix.height // 60))))
    grid = cv2.bitwise_or(horizontal, vertical)
    contours, _ = cv2.findContours(grid, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    detections = []
    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)
        if w < 60 or h < 35 or w * h > .3 * pix.width * pix.height:
            continue
        rows = np.flatnonzero((horizontal[y:y+h, x:x+w] > 0).mean(axis=1) > .6)
        cols = np.flatnonzero((vertical[y:y+h, x:x+w] > 0).mean(axis=0) > .6)
        def bands(indices):
            return sum(i == 0 or value > indices[i-1] + 2 for i, value in enumerate(indices))
        if bands(rows) < 3 or bands(cols) < 3:
            continue
        x1, x2 = x * context.page_width_points / pix.width, (x + w) * context.page_width_points / pix.width
        y1, y2 = y * context.page_height_points / pix.height, (y + h) * context.page_height_points / pix.height
        detections.append(LayoutDetection('table', ((x1,y1),(x2,y1),(x2,y2),(x1,y2)),
                                          source=RegionSource.TRACE_C_RULED_GRID))
    return tuple(detections)
