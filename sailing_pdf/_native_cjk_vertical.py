# SPDX-License-Identifier: Apache-2.0
"""Conservative native CJK vertical columns, using visible glyph geometry only."""

from __future__ import annotations

import math

from .paper_columnfix import Paragraph, TextLine, median, union_box


def _cjk(text):
    return bool(text) and all(
        "\u3000" <= c <= "\u30ff" or "\u3400" <= c <= "\u9fff" or "\uf900" <= c <= "\ufaff"
        for c in text
    )


def paragraphs(glyphs, *, limit=200000, _work=None):
    work = {} if _work is None else _work
    work.update(spent=0, limit=limit, limited=False, columns=0, vertical_glyphs=0)
    if not 30 <= len(glyphs) <= 20000:
        return None
    if len(glyphs) * 3 > limit:
        work["limited"] = True
        return None
    work["spent"] = len(glyphs) * 3
    cjk = [g for g in glyphs if _cjk(g.char)]
    if len(cjk) < len(glyphs) * 0.7:
        return None
    # Upright CJK stacked vertically differs from a sideways horizontal page.
    if sum(g.upright for g in cjk) < len(cjk) * 0.9:
        return None
    if any(
        not all(math.isfinite(v) for v in (g.x0, g.y0, g.x1, g.y1)) or g.x1 <= g.x0 or g.y1 <= g.y0
        for g in glyphs
    ):
        return None
    size = median([min(g.x1 - g.x0, g.y1 - g.y0) for g in cjk])
    if size <= 0:
        return None
    page_box = union_box([g.bbox for g in glyphs])

    class Ambiguous(Exception):
        pass

    def split(items, axis, gap):
        start, end = ("y0", "y1") if axis == "y" else ("x0", "x1")
        ordered = sorted(items, key=lambda g: getattr(g, start))
        if axis == "y":
            reach, widest = -math.inf, 0
            for g in ordered:
                if math.isfinite(reach):
                    widest = max(widest, g.y0 - reach)
                reach = max(reach, g.y1)
            # Split the main whitespace first, so name/heading letter spacing
            # does not become a new band before its own column is isolated.
            gap = max(gap, widest * 0.6)
        groups, reach = [], -math.inf
        for g in ordered:
            if not groups or getattr(g, start) - reach > gap:
                groups.append([])
            groups[-1].append(g)
            reach = max(reach, getattr(g, end))
        return groups

    def walk(items, depth=0):
        cost = len(items) * 6
        if depth > 8 or work["spent"] + cost > limit:
            work["limited"] = True
            raise Ambiguous
        work["spent"] += cost
        box = union_box([g.bbox for g in items])
        # Running headers/page numbers can remain horizontal on a vertical page.
        # Restrict this exception to short, aligned text at the page extremities.
        if (
            len(items) <= 24
            and box.height <= size * 1.8
            and (box.y1 <= page_box.y0 + size * 3 or box.y0 >= page_box.y1 - size * 3)
            and max(g.cy for g in items) - min(g.cy for g in items) <= size * 0.6
        ):
            row = sorted(items, key=lambda g: (g.x0, g.index))
            text = "".join(g.char for g in row)
            return [Paragraph(text, box, (TextLine(text, box, (tuple(row),)),))]
        ordered = sorted(items, key=lambda g: (g.cy, g.index))
        coherent = all(
            b.cy - a.cy >= min(a.y1 - a.y0, b.y1 - b.y0) * 0.25
            for a, b in zip(ordered, ordered[1:])
        )
        if len(items) == 1 or box.width <= size * 1.8 and coherent:
            if (
                len(items) >= 6
                and sum(_cjk(g.char) for g in items) >= len(items) * 0.8
                and box.height >= size * 4
            ):
                work["columns"] += 1
                work["vertical_glyphs"] += len(items)
            text = "".join(g.char for g in ordered)
            line = TextLine(text, box, (tuple(ordered),))
            return [Paragraph(text, box, (line,))]
        bands = split(items, "y", size * 1.25)
        if len(bands) > 1:
            return [p for band in bands for p in walk(band, depth + 1)]
        columns = split(items, "x", max(0.5, size * 0.12))
        if len(columns) > 1:
            return [p for column in reversed(columns) for p in walk(column, depth + 1)]
        raise Ambiguous

    try:
        result = walk(glyphs)
    except Ambiguous:
        return None
    if work["columns"] < 3 or work["vertical_glyphs"] < len(glyphs) * 0.65:
        return None
    if sum(len(line._groups[0]) for p in result for line in p.lines) != len(glyphs):
        return None
    return tuple(result)
