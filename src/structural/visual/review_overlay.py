"""Offline, source-revalidated SVG overlays for human review, never evidence."""
import base64
import json
from pathlib import Path

from ...ocr.checkpoints import _check_path, _durable_write
from .samples import load_sample, inspect_result


def write_review_overlay(sample, output, destination, *, workspace=None):
    destination = Path(destination)
    _check_path(destination)
    if destination.suffix != '.svg' or destination.exists():
        raise ValueError('Review overlay requires a fresh SVG destination')
    # Revalidate both authoritative source/crop and all saved proposal bindings.
    _, _, request = load_sample(sample, workspace=workspace)
    inspect_result(sample, output, workspace=workspace)
    proposals = [json.loads(line) for line in (Path(output)/'visual_proposals.jsonl').read_text().splitlines()]
    width, height = request.render['pixel_width'], request.render['pixel_height']
    image = base64.b64encode(Path(request.image_path).read_bytes()).decode('ascii')
    elements = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
                '<title>Source-bound visual proposals: human review only, not engineering evidence</title>',
                f'<image width="{width}" height="{height}" href="data:image/png;base64,{image}"/>']
    for index, proposal in enumerate(proposals):
        x0, y0, x1, y1 = proposal['observation']['bbox_px']
        elements.append(f'<rect x="{x0}" y="{y0}" width="{x1-x0}" height="{y1-y0}" fill="none" stroke="red" stroke-width="1"/>')
        elements.append(f'<text x="{x0}" y="{max(10,y0-3)}" fill="red" font-size="10">{index}</text>')
    elements.append('</svg>')
    _durable_write(destination, '\n'.join(elements))
    destination.chmod(0o600)
    return destination
