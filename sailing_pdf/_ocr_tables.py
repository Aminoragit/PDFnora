# SPDX-License-Identifier: Apache-2.0
"""Ruled OCR tables: original word boxes, atomic grids and bounded pixel probes."""
from __future__ import annotations

from bisect import bisect_left, bisect_right

from .paper_columnfix import Box
from . import tables


def raster_rules(image, dimensions, *, faint=False):
    """Long ink runs only, at <=1600 px; no image arrays or layout model.

    Up to two missing pixels bridge scan dashes. At least 60% of a proposed run
    must be ink; ordinary letter strokes are too short to qualify as rules.
    """
    from PIL import Image
    ratio = min(1, 1600 / max(image.size))
    size = tuple(max(1, round(v * ratio)) for v in image.size)
    horizontal, vertical = [], []
    with image.resize(size, Image.Resampling.BOX) as small:
        with small.point(lambda p: 255 if p < (225 if faint else 150) else 0) as ink:
            def probe(bitmap, target, axis):
                width, height = bitmap.size
                minimum = max(28, width * (.06 if axis == 0 else .025))
                with bitmap.resize((1, height), Image.Resampling.BOX) as projection:
                    amounts = list(projection.get_flattened_data()) if hasattr(projection, "get_flattened_data") else list(projection.getdata())
                for y, amount in enumerate(amounts):
                    fraction, bridge = (.45, 4) if faint else (.6, 2)
                    if amount < 255 * minimum / width * fraction:
                        continue
                    with bitmap.crop((0, y, width, y + 1)) as row:
                        values, _ = row.getprojection()
                    start, last, count = None, 0, 0
                    for x, value in enumerate([*values, *([0] * (bridge + 1))]):
                        if value:
                            if start is None:
                                start, count = x, 0
                            last, count = x, count + 1
                        elif start is not None and x - last > bridge:
                            if last - start + 1 >= minimum and count >= (last - start + 1) * fraction:
                                scale_y = dimensions[1 - axis] / height
                                scale_x = dimensions[axis] / width
                                target.append((y * scale_y, start * scale_x, (last + 1) * scale_x))
                                if len(target) > 4096:
                                    raise tables.TooComplex
                            start = None
            probe(ink, horizontal, 0)
            if len(horizontal) >= 3:
                with ink.transpose(Image.Transpose.TRANSPOSE) as turned:
                    probe(turned, vertical, 1)
    if faint:
        # Filled header rectangles are broad bands, not many parallel rules.
        def thin(edges, resolution):
            result = []
            for group in tables._cluster(edges, lambda e: e[0], resolution * 1.1):
                # Short letter stems can touch a long dotted rule's position
                # cluster. Compare like lengths before testing band thickness;
                # otherwise the text wrongly hides the entire thin rule.
                longest = max(e[2] - e[1] for e in group)
                long = [e for e in group if e[2] - e[1] >= longest * .8]
                for band in tables._cluster(long, lambda e: e[0], resolution * 1.1):
                    if max(e[0] for e in band) - min(e[0] for e in band) <= resolution * 3:
                        result.extend(band)
            return result
        horizontal = thin(horizontal, dimensions[1] / size[1])
        vertical = thin(vertical, dimensions[0] / size[0])
    return horizontal, vertical


def _faint_cells(cells, hints):
    """Faint/dotted rules are admitted only inside an already confirmed grid."""
    box = Box(*tables.cells_bbox(cells))
    h = [(y, x0, x1) for x0, y0, x1, y1 in cells for y in (y0, y1)]
    v = [(x, y0, y1) for x0, y0, x1, y1 in cells for x in (x0, x1)]
    horizontal, vertical = hints
    h += [(y, left, right) for y, left, right in horizontal
          if box.y0 - 2 <= y <= box.y1 + 2 and box.x0 - 2 <= left < right <= box.x1 + 2
          and right - left >= box.width * .45
          and min(abs(left - box.x0), abs(right - box.x1)) <= 2]
    for x, top, bottom in vertical:
        if not (box.x0 - 2 <= x <= box.x1 + 2 and box.y0 - 2 <= top < bottom <= box.y1 + 2
                and bottom - top >= box.height * .45
                and min(abs(top - box.y0), abs(bottom - box.y1)) <= 2):
            continue
        if not any(abs(x - old_x) < 2 for old_x, _a, _b in v):
            ends = [y for y, left, right in horizontal
                    if min(abs(left - x), abs(right - x)) < 2
                    and box.y0 < y < box.y1 and right - left < box.width * .9]
            if len(ends) >= 3:
                # A body divider can appear to reach into the merged header
                # through the header's letters. Repeated partial row endpoints
                # identify its first real boundary below that header.
                boundaries = [y for _left, y0, _right, y1 in cells for y in (y0, y1)
                              if box.y0 + 2 < y < min(ends)]
                if boundaries:
                    top = max(top, max(boundaries))
        v.append((x, top, bottom))
    groups = tables.find_cell_groups(h, v)
    return max(groups, key=len) if groups else cells


def grid_geometry(page, memo):
    if "ocr_table_groups" in memo:
        return memo["ocr_table_groups"]
    horizontal, vertical, complex_rules = tables.ruling_edges(page)
    vector = [] if complex_rules else tables.find_cell_groups(horizontal, vertical)
    raster = tables.find_cell_groups(*memo.get("ocr_table_rules", ((), ())))
    groups = list(vector)
    for group in raster:
        box = Box(*tables.cells_bbox(group))
        if not any(_overlap(box, Box(*tables.cells_bbox(old))) > .7 for old in groups):
            groups.append(group)
    groups = [_faint_cells(cells, memo.get("ocr_faint_rules", ((), ()))) for cells in groups]
    memo["ocr_table_groups"] = groups
    return groups


def without_rules(image, groups, dimensions):
    """A recognition-only copy: erase verified cell edges, keep source pixels."""
    from PIL import ImageDraw
    cleaned = image.copy()
    draw = ImageDraw.Draw(cleaned)
    sx, sy = image.width / dimensions[0], image.height / dimensions[1]
    edges = set()
    for cells in groups:
        if len(cells) < 4:
            continue
        for x0, y0, x1, y1 in cells:
            edges.update(((x0, y0, x1, y0), (x0, y1, x1, y1),
                          (x0, y0, x0, y1), (x1, y0, x1, y1)))
    for x0, y0, x1, y1 in edges:
        draw.line((round(x0 * sx), round(y0 * sy), round(x1 * sx), round(y1 * sy)),
                  fill=255, width=max(1, round(min(sx, sy) * 1.25)))
    return cleaned


def grid_only(image, groups, dimensions):
    """A table-only raster can contain an invisible native text layer."""
    from PIL import Image
    ratio = min(1, 800 / max(image.size))
    size = tuple(max(1, round(v * ratio)) for v in image.size)
    with image.resize(size, Image.Resampling.BOX) as small:
        with small.point(lambda p: 255 if p < 150 else 0) as ink:
            bounds = ink.getbbox()
    if bounds is None:
        return False
    x0, y0, x1, y1 = (bounds[i] * dimensions[i % 2] / size[i % 2] for i in range(4))
    for cells in groups:
        left, top, right, bottom = tables.cells_bbox(cells)
        if len(cells) >= 4 and left - 3 <= x0 and top - 3 <= y0 and x1 <= right + 3 and y1 <= bottom + 3:
            return True
    return False


def _word_rows(words):
    rows = []
    for word in sorted(words, key=lambda w: (w.bbox.center_y, w.bbox.x0)):
        if rows and abs(word.bbox.center_y - rows[-1][0].bbox.center_y) <= max(
                1, min(word.bbox.height, rows[-1][0].bbox.height) * .55):
            rows[-1].append(word)
        else:
            rows.append([word])
    return [sorted(row, key=lambda w: w.bbox.x0) for row in rows]


def _cell_text(words):
    from ._ocr import _word_text
    return " ".join(_word_text(row) for row in _word_rows(words))


def extract_tables(page, lines, memo, existing, *, force):
    """Return OCR tables and remaining lines; never borrow native glyph text."""
    from .extraction import Table, TableCell, _table_strings
    from ._ocr import _reconstruct_lines
    if "ocr_table_groups" not in memo:
        try:
            grid_geometry(page, memo)
        except tables.TooComplex:
            return [], lines, ("ocr_tables_too_complex",)
    words = [word for line in lines for word in line.words]
    ordered = sorted(enumerate(words), key=lambda item: item[1].bbox.center_y)
    ys = [w.bbox.center_y for _, w in ordered]
    used, found, budget = set(), [], tables.MAX_TABLE_STEPS
    for cells in memo["ocr_table_groups"]:
        box = Box(*tables.cells_bbox(cells))
        if not force and any(_overlap(box, t.bbox) > .7 for t in existing):
            continue
        texts, owned = {}, set()
        for x0, y0, x1, y1 in cells:
            first, last = bisect_left(ys, y0), bisect_right(ys, y1)
            budget -= last - first
            if budget < 0:
                return [], lines, ("ocr_tables_too_complex",)
            members = [(i, word) for i, word in ordered[first:last]
                       if x0 <= (word.bbox.x0 + word.bbox.x1) / 2 < x1
                       and i not in owned and i not in used]
            owned.update(i for i, _ in members)
            texts[x0, y0] = _cell_text([w for _, w in members])
        tops, lefts = sorted({c[1] for c in cells}), sorted({c[0] for c in cells})
        grid = [[texts.get((x, y)) for x in lefts] for y in tops]
        if len(grid) < 2 or len(lefts) < 2 or sum(sum(bool(v) for v in row) >= 2 for row in grid) < 2:
            continue
        rows, content, markdown = _table_strings(grid)
        spans = tables.cell_spans(cells)
        table_cells = tuple(sorted((TableCell(r, c, rs, cs, rows[r][c], Box(*cell))
            for cell, (r, c, rs, cs) in zip(cells, spans)), key=lambda cell: (cell.row, cell.column)))
        found.append(Table(box, rows, content, markdown, table_cells))
        used.update(owned)
    if not used:
        return found, lines, ()
    # Remove only words that actually entered accepted cells. Fragments outside
    # the grid remain in the text; none are discarded by a table bounding box.
    used_ids = {id(words[i]) for i in used}
    remaining = _reconstruct_lines([[w for w in line.words if id(w) not in used_ids]
                                   for line in lines if any(id(w) not in used_ids for w in line.words)])
    memo["ocr_tables"] = found
    return found, remaining, ("ocr_tables_reconstructed",)


def _overlap(a, b):
    intersection = max(0, min(a.x1, b.x1) - max(a.x0, b.x0)) * max(0, min(a.y1, b.y1) - max(a.y0, b.y0))
    return intersection / max(1, min(a.width * a.height, b.width * b.height))


def ordered_words(result, lines):
    """The same cached OCR words, in block and table-cell reading order."""
    words = [word for line in lines for word in line.words]
    ordered = sorted(enumerate(words), key=lambda item: item[1].bbox.center_y)
    ys, used, output = [w.bbox.center_y for _, w in ordered], set(), []
    for block_no, block in enumerate(result.blocks):
        boxes = [cell.bbox for cell in block.cells] if block.type == "table" else [block.rect]
        line_no = 0
        for box in boxes:
            first, last = bisect_left(ys, box.y0), bisect_right(ys, box.y1)
            members = [(i, word) for i, word in ordered[first:last]
                       if box.x0 <= (word.bbox.x0 + word.bbox.x1) / 2 <= box.x1 and i not in used]
            used.update(i for i, _ in members)
            for row in _word_rows([word for _, word in members]):
                for word_no, word in enumerate(row):
                    output.append((word.bbox.x0, word.bbox.y0, word.bbox.x1, word.bbox.y1,
                                   word.text, block_no, line_no, word_no))
                line_no += 1
    return tuple(output)
