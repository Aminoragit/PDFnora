# SPDX-License-Identifier: Apache-2.0
"""Ruled OCR tables: original word boxes, atomic grids and bounded pixel probes."""
from __future__ import annotations

from bisect import bisect_left, bisect_right
import re

from .paper_columnfix import Box
from ._ocr_geometry import reading_box
from . import tables


_INK = re.compile(rb'[^\x00]+')  # a run of consecutive ink pixels in one row


def _row_runs(row, width, bridge):
    """``(start, last, count)`` of the ink runs of one row's 0/255 bytes: runs of ink
    pixels joined across gaps of at most ``bridge`` pixels, ``count`` their ink."""
    start = last = None
    count = 0
    for match in _INK.finditer(row):
        a, b = match.span()
        if start is not None and a - last - 1 <= bridge:
            last, count = b - 1, count + b - a
            continue
        if start is not None:
            yield start, last, count
        start, last, count = a, b - 1, b - a
    if start is not None:
        yield start, last, count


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
                # A grayscale bitmap's rows are slices of its bytes: the runs come
                # from them at C speed, as the pixel walk below would find them.
                data = bitmap.tobytes() if bitmap.mode == 'L' else None
                for y, amount in enumerate(amounts):
                    fraction, bridge = (.45, 4) if faint else (.6, 2)
                    if amount < 255 * minimum / width * fraction:
                        continue
                    if data is not None:
                        for start, last, count in _row_runs(data[y * width:(y + 1) * width], width, bridge):
                            if last - start + 1 >= minimum and count >= (last - start + 1) * fraction:
                                scale_y = dimensions[1 - axis] / height
                                scale_x = dimensions[axis] / width
                                target.append((y * scale_y, start * scale_x, (last + 1) * scale_x))
                                if len(target) > 4096:
                                    raise tables.TooComplex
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


def without_rules(image, groups, dimensions, *, softened=False):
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
    probe_budget = 2_000_000
    for x0, y0, x1, y1 in sorted(edges):
        thickness = max(1, round(min(sx, sy) * 1.25))
        if softened:
            horizontal = y0 == y1
            coordinate = round(y0 * sy if horizontal else x0 * sx)
            start, end = (round(x0 * sx), round(x1 * sx)) if horizontal else (round(y0 * sy), round(y1 * sy))
            radius = max(3, round(min(sx, sy) * 2.5))
            bounds = ((max(0, start), max(0, coordinate - radius), min(image.width, end), min(image.height, coordinate + radius + 1))
                      if horizontal else
                      (max(0, coordinate - radius), max(0, start), min(image.width, coordinate + radius + 1), min(image.height, end)))
            pixels = max(0, bounds[2] - bounds[0]) * max(0, bounds[3] - bounds[1])
            if 0 < pixels <= probe_budget:
                probe_budget -= pixels
                from PIL import Image
                with image.crop(bounds) as strip:
                    with strip.point(lambda p: 255 if p < 220 else 0) as ink:
                        size = (1, ink.height) if horizontal else (ink.width, 1)
                        with ink.resize(size, Image.Resampling.BOX) as projection:
                            positions = [i for i, value in enumerate(projection.tobytes()) if value >= 140]
                if positions:
                    origin = bounds[1] if horizontal else bounds[0]
                    thickness = max(thickness, 2 * max(abs(origin + positions[0] - coordinate),
                                                       abs(origin + positions[-1] - coordinate)) + 1)
        draw.line((round(x0 * sx), round(y0 * sy), round(x1 * sx), round(y1 * sy)),
                  fill=255, width=thickness)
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
    for word in sorted(words, key=lambda w: (reading_box(w).center_y, reading_box(w).x0)):
        if rows and abs(reading_box(word).center_y - reading_box(rows[-1][0]).center_y) <= max(
                1, min(reading_box(word).height, reading_box(rows[-1][0]).height) * .55):
            rows[-1].append(word)
        else:
            rows.append([word])
    return [sorted(row, key=lambda w: reading_box(w).x0) for row in rows]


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
    ordered = sorted(enumerate(words), key=lambda item: reading_box(item[1]).center_y)
    ys = [reading_box(w).center_y for _, w in ordered]
    frame = memo.get('ocr_frame')
    used, found, budget = set(), [], tables.MAX_TABLE_STEPS
    for cells in memo["ocr_table_groups"]:
        box = Box(*tables.cells_bbox(cells))
        if not force and any(_overlap(box, frame.to_reading(t.bbox) if frame else t.bbox) > .7 for t in existing):
            continue
        texts, owned = {}, set()
        for x0, y0, x1, y1 in cells:
            first, last = bisect_left(ys, y0), bisect_right(ys, y1)
            budget -= last - first
            if budget < 0:
                return [], lines, ("ocr_tables_too_complex",)
            members = [(i, word) for i, word in ordered[first:last]
                       if x0 <= (reading_box(word).x0 + reading_box(word).x1) / 2 < x1
                       and i not in owned and i not in used]
            owned.update(i for i, _ in members)
            texts[x0, y0] = _cell_text([w for _, w in members])
        tops, lefts = sorted({c[1] for c in cells}), sorted({c[0] for c in cells})
        grid = [[texts.get((x, y)) for x in lefts] for y in tops]
        if len(grid) < 2 or len(lefts) < 2 or sum(sum(bool(v) for v in row) >= 2 for row in grid) < 2:
            continue
        spans = tables.cell_spans(cells)
        # Merged cells render as HTML spans, exactly as on native tables.
        rows, content, markdown = _table_strings(grid, spans=spans)
        table_cells = []
        for cell, (r, c, rs, cs) in zip(cells, spans):
            cell_box = Box(*cell)
            table_cell = TableCell(r, c, rs, cs, rows[r][c], frame.to_source(cell_box) if frame else cell_box)
            if frame:
                table_cell.__dict__['reading_bbox'] = cell_box
            table_cells.append(table_cell)
        table_cells = tuple(sorted(table_cells, key=lambda cell: (cell.row, cell.column)))
        physical_box = frame.to_source(box) if frame else box
        found.append(Table(physical_box, rows, content, markdown, table_cells))
        if frame:
            memo.setdefault('human_block_boxes', {})[content, physical_box] = box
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


def _append_word(output, word, block_no, line_no, word_no):
    if (getattr(word, 'space_before', None) is False and output
            and output[-1][5:7] == (block_no, line_no)):
        previous = output[-1]
        output[-1] = (min(previous[0], word.bbox.x0), min(previous[1], word.bbox.y0),
            max(previous[2], word.bbox.x1), max(previous[3], word.bbox.y1),
            previous[4] + word.text, *previous[5:])
        return word_no
    output.append((word.bbox.x0, word.bbox.y0, word.bbox.x1, word.bbox.y1,
                   word.text, block_no, line_no, word_no))
    return word_no + 1


def ordered_words(result, lines, memo=None):
    """The same cached OCR words, in block and table-cell reading order."""
    if memo is not None and memo.get('word_source_lines') is not None:
        lines = memo['word_source_lines']
    words = [word for line in lines for word in line.words]
    positions = {id(word): (line_no, word_no) for line_no, line in enumerate(lines)
                 for word_no, word in enumerate(line.words)}
    ordered = sorted(enumerate(words), key=lambda item: reading_box(item[1]).center_y)
    ys, used, output = [reading_box(w).center_y for _, w in ordered], set(), []
    memo = {} if memo is None else memo
    frame = memo.get('ocr_frame')
    if frame:
        physical = sorted(enumerate(words), key=lambda item: item[1].bbox.center_y)
        physical_ys = [word.bbox.center_y for _, word in physical]
    else:
        physical, physical_ys = ordered, ys
    logical = {(word.text, word.bbox): (line_no, word_no)
               for line_no, line in enumerate(memo.get('human_reading_lines', ()))
               for word_no, word in enumerate(line.words)}
    offset = len(memo.get('human_reading_lines', ()))
    for word in words:
        source_line, source_word = positions[id(word)]
        positions[id(word)] = logical.get((word.text, word.bbox), (offset + source_line, source_word))
    ocr_ids = {id(word) for line in memo.get('ocr_lines', ((), 0))[0] for word in line.words}
    native_cells, glyph_word_owners = {}, {}
    prepared = memo.get('prepared')
    if prepared and any(block.type == 'table' and block.source != 'ocr' for block in result.blocks):
        from .tables import cell_rows, MAX_TABLE_STEPS, TooComplex
        from .paper_columnfix import _text_rows, _word_groups, _word, Word
        glyphs, chars = prepared
        native_frame = memo.get('native_geometry')
        if native_frame:
            from ._native_geometry import normalized_glyphs
            glyphs = normalized_glyphs(glyphs, native_frame)
        budget, taken = [MAX_TABLE_STEPS], set()
        try:
            for block_no, block in enumerate(result.blocks):
                if block.type != 'table' or block.source == 'ocr':
                    continue
                boxes = [native_frame.to_reading(cell.bbox) if native_frame else cell.bbox for cell in block.cells]
                cells = [(box.x0, box.y0, box.x1, box.y1) for box in boxes]
                owners = {}
                _, occupied = cell_rows(cells, glyphs, chars, taken, budget, owners)
                taken.update(occupied)
                rows = []
                for cell in cells:
                    members = owners.get(cell[:2], ())
                    for row in _text_rows(members):
                        words_in_row = [_word(group) for group in _word_groups(row, chars)]
                        if native_frame:
                            words_in_row = [Word(word.text, native_frame.to_source(word.bbox)) for word in words_in_row]
                        rows.append(words_in_row)
                native_cells[block_no] = rows, occupied
        except TooComplex:
            native_cells.clear()
        if native_cells:
            offset = 0
            for line in lines:
                for word_no, group in enumerate(line._groups):
                    for glyph in group:
                        glyph_word_owners.setdefault(glyph.index, []).append(offset + word_no)
                offset += len(line.words)
    owned_lines = memo.get('text_block_lines', memo.get('human_block_lines', {}))
    indices = {}
    if owned_lines:
        for i, word in enumerate(words):
            indices.setdefault((word.text, word.bbox), []).append(i)
    for block_no, block in enumerate(result.blocks):
        if block_no in native_cells:
            rows, occupied = native_cells[block_no]
            for index in occupied:
                used.update(glyph_word_owners.get(index, ()))
            for line_no, row in enumerate(rows):
                word_no = 0
                for word in row:
                    word_no = _append_word(output, word, block_no, line_no, word_no)
            continue
        known = owned_lines.get((block.content, block.rect)) if block.type == 'text' else None
        if known is not None:
            # Use the exact lines that produced the text block. A native text
            # box can overlap a scanned paragraph or another column; selecting
            # words again by its rectangle can borrow its neighbor's payloads.
            for line_no, line in enumerate(known):
                word_no = 0
                for word in line.words:
                    used.update(indices.get((word.text, word.bbox), ()))
                    word_no = _append_word(output, word, block_no, line_no, word_no)
            continue
        if block.type == 'table':
            boxes = [(reading_box(cell), bool(frame and hasattr(cell, 'reading_bbox'))) for cell in block.cells]
        else:
            bounds = memo.get('human_block_boxes', {})
            box = bounds.get((block.content, block.rect))
            boxes = [(box if box is not None else frame.to_reading(block.rect) if frame else block.rect,
                      bool(frame and block.source in ('ocr', 'hybrid')))]
            if not frame or block.source == 'native':
                boxes = [(block.rect, False)]
        line_no = 0
        for box, normalized in boxes:
            selected, centers = (ordered, ys) if normalized else (physical, physical_ys)
            first, last = bisect_left(centers, box.y0), bisect_right(centers, box.y1)
            members = [(i, word) for i, word in selected[first:last]
                       if box.x0 <= ((reading_box(word).x0 + reading_box(word).x1) / 2 if normalized
                                     else (word.bbox.x0 + word.bbox.x1) / 2) <= box.x1 and i not in used]
            if ocr_ids and block.source in ('ocr', 'native'):
                members = [(i, word) for i, word in members if (id(word) in ocr_ids) == (block.source == 'ocr')]
            elif frame and block.source == 'hybrid':
                members = [(i, word) for i, word in members if id(word) in ocr_ids]
                first, last = bisect_left(physical_ys, block.rect.y0), bisect_right(physical_ys, block.rect.y1)
                members.extend((i, word) for i, word in physical[first:last]
                               if id(word) not in ocr_ids and i not in used
                               and block.rect.x0 <= (word.bbox.x0 + word.bbox.x1) / 2 <= block.rect.x1)
            used.update(i for i, _ in members)
            # Reuse reconstructed lines. A noisy/tall word box must not move a
            # word behind the sentence after text extraction has ordered it.
            rows = {}
            for _, word in members:
                source_line, source_word = positions[id(word)]
                rows.setdefault(source_line, []).append((source_word, word))
            for source_line in sorted(rows):
                row = [word for _, word in sorted(rows[source_line], key=lambda item: item[0])]
                word_no = 0
                for word in row:
                    word_no = _append_word(output, word, block_no, line_no, word_no)
                line_no += 1
    return tuple(output)
