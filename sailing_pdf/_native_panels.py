# SPDX-License-Identifier: Apache-2.0
"""Read repeated native diagram panels without rasterizing or recognizing text."""
from __future__ import annotations

import ctypes

from ._engine import pdfium_raw as raw
from .paper_columnfix import (Box, _get_lines, apply_rect,
                              multiply, page_size, paragraph_blocks, union_box, visible_matrix)


def _filled_boxes(page):
    """Bounded native walk; filled closed paths describe rounded panel interiors."""
    if not hasattr(page, 'raw'):
        return []
    from .tables import _matrix
    pending = [(iter(raw.FPDFPage_GetObject(page.raw, i)
                     for i in range(raw.FPDFPage_CountObjects(page.raw))), visible_matrix(page), 0)]
    values = [ctypes.c_float() for _ in range(4)]
    fill, stroke = ctypes.c_int(), ctypes.c_int()
    width, height = page_size(page)
    boxes, budget = [], 10000
    while pending and budget:
        iterator, parent, depth = pending[-1]
        handle = next(iterator, None)
        if handle is None:
            pending.pop()
            continue
        budget -= 1
        kind = raw.FPDFPageObj_GetType(handle)
        if kind == raw.FPDF_PAGEOBJ_FORM and depth < 15:
            matrix = _matrix(handle)
            if matrix:
                pending.append((iter(map(lambda i, owner=handle: raw.FPDFFormObj_GetObject(owner, i),
                                range(raw.FPDFFormObj_CountObjects(handle)))),
                                multiply(matrix, parent), depth + 1))
        elif kind == raw.FPDF_PAGEOBJ_PATH:
            count = raw.FPDFPath_CountSegments(handle)
            if not 4 <= count <= 32 or not raw.FPDFPath_GetDrawMode(handle, fill, stroke) or not fill.value:
                continue
            segment = raw.FPDFPath_GetPathSegment(handle, count - 1)
            if not segment or not raw.FPDFPathSegment_GetClose(segment):
                continue
            if not raw.FPDFPageObj_GetBounds(handle, *values):
                continue
            box = Box(*apply_rect(parent, tuple(v.value for v in values)))
            if (width * .07 <= box.width <= width * .45 and 15 <= box.height <= height * .65
                    and box.x0 >= 0 and box.y0 >= 0 and box.x1 <= width and box.y1 <= height):
                boxes.append(box)
                if len(boxes) > 128:
                    return []
    return [] if pending else boxes


def panel_layout(page, glyphs, chars, settings):
    """Return logical panel paragraphs only when repeated borders give evidence."""
    if len(glyphs) > 20000:
        return None
    boxes = _filled_boxes(page)
    bodies = [box for box in boxes if box.height >= 40 and box.height >= box.width * .6]
    best = []
    for anchor in bodies:
        row = [box for box in bodies if abs(box.y0 - anchor.y0) <= 2
               and abs(box.y1 - anchor.y1) <= 2 and .8 <= box.width / anchor.width <= 1.25]
        row.sort(key=lambda box: box.x0)
        if (3 <= len(row) <= 8 and all(a.x1 + 2 <= b.x0 for a, b in zip(row, row[1:]))
                and len(row) > len(best)):
            best = row
    if not best or len(glyphs) * len(best) > 200000:
        return None
    containers = []
    for body in best:
        headers = [box for box in boxes if box.y1 <= body.y0 and
                   body.y0 - box.y1 <= max(12, body.height * .2) and box.height <= body.height * .6
                   and min(body.x1, box.x1) - max(body.x0, box.x0) >= body.width * .8]
        containers.append(union_box([body, max(headers, key=lambda box: box.y1)]) if headers else body)
    groups = [[] for _ in containers]
    remaining = []
    for glyph in glyphs:
        cy = glyph.cy
        owner = next((i for i, box in enumerate(containers)
                      if box.x0 + 3 <= glyph.x0 and glyph.x1 <= box.x1 - 3
                      and box.y0 <= cy <= box.y1), None)
        (remaining if owner is None else groups[owner]).append(glyph)
    if sum(len(group) >= 30 for group in groups) < 3:
        return None
    top = min(box.y0 for box in containers)
    above = [glyph for glyph in remaining if glyph.cy < top]
    below = [glyph for glyph in remaining if glyph.cy >= top]
    paragraphs, lines = [], []
    for group in [above, *groups, below]:
        current = _get_lines(group, chars, settings)
        lines.extend(current)
        paragraphs.extend(paragraph_blocks(current, settings))
    # An exact glyph partition and original source payloads: no OCR or invented text.
    assert len(above) + len(below) + sum(map(len, groups)) == len(glyphs)
    return tuple(lines), tuple(paragraphs)
