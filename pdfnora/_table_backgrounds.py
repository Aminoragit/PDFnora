# SPDX-License-Identifier: Apache-2.0
"""Exclude broad fill boundaries that cut through native text, not drawn rules."""
from __future__ import annotations

import ctypes
from collections import Counter


def filter_edges(page, glyphs, horizontal, vertical, visible, size):
    """Only large, unstroked, opaque rectangles with repeated crossing ink.

    Inspect top-level objects within fixed limits. Edges from other objects,
    including a coincident real stroke, retain their separate ownership.
    A skipped optional check leaves the original rules intact.
    """
    from ._engine import pdfium_raw as raw
    from ._native_visibility import _Narrow
    from .tables import _matrix, _segments
    from .paper_columnfix import multiply
    count = raw.FPDFPage_CountObjects(page.raw)
    if count > 2000 or len(glyphs) > 20000 or not glyphs:
        return horizontal, vertical
    width, height = size
    # Ordinary tables have no long edge running through several characters.
    long_v = [edge for edge in vertical if edge[2] - edge[1] >= height * .3]
    long_h = [edge for edge in horizontal if edge[2] - edge[1] >= width * .3]
    if not long_v and not long_h:
        return horizontal, vertical
    removed_h, removed_v, candidates = Counter(), Counter(), 0
    fill, stroke = ctypes.c_int(), ctypes.c_int()
    narrow = _Narrow(visible)
    for index in range(count):
        obj = raw.FPDFPage_GetObject(page.raw, index)
        if not obj or raw.FPDFPageObj_GetType(obj) != raw.FPDF_PAGEOBJ_PATH:
            continue
        if (raw.FPDFPath_CountSegments(obj) != 5
                or not raw.FPDFPath_GetDrawMode(obj, fill, stroke) or not fill.value or stroke.value):
            continue
        # Edge positions lie within the points' box, so a provably narrower path
        # fails the size test below; skip reading its segments.
        if narrow(obj, width * .3, height * .3, unstroked=True):
            continue
        matrix = _matrix(obj)
        if matrix is None:
            continue
        hs, vs = [], []
        _segments(obj, 5, multiply(matrix, visible), hs, vs)
        if len(hs) != 2 or len(vs) != 2:
            continue
        left, right = sorted(edge[0] for edge in vs)
        top, bottom = sorted(edge[0] for edge in hs)
        if (right - left < width * .3 or bottom - top < height * .3
                or (right - left) * (bottom - top) < width * height * .25
                or any(abs(start - left) > .01 or abs(end - right) > .01 for _y, start, end in hs)
                or any(abs(start - top) > .01 or abs(end - bottom) > .01 for _x, start, end in vs)):
            continue
        candidates += 1
        if candidates > 16:
            return horizontal, vertical
        red, green, blue, alpha = (ctypes.c_uint() for _ in range(4))
        if not raw.FPDFPageObj_GetFillColor(obj, red, green, blue, alpha) or alpha.value != 255:
            continue
        for edges, removed, upright in ((vs, removed_v, True), (hs, removed_h, False)):
            for edge in edges:
                position, start, end = edge
                crossing = [g.cy if upright else (g.x0 + g.x1) / 2 for g in glyphs
                            if g.char.isalnum()
                            and (g.x0 + .1 < position < g.x1 - .1 and start < g.cy < end if upright else
                                 g.y0 + .1 < position < g.y1 - .1 and start < (g.x0 + g.x1) / 2 < end)]
                if len(crossing) >= 3 and max(crossing) - min(crossing) >= max(12, (end - start) * .05):
                    removed[edge] += 1

    def retain(edges, removed):
        result = []
        for edge in edges:
            if removed[edge]:
                removed[edge] -= 1
            else:
                result.append(edge)
        return result

    if not removed_h and not removed_v:
        return horizontal, vertical
    return retain(horizontal, removed_h), retain(vertical, removed_v)
