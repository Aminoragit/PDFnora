# SPDX-License-Identifier: Apache-2.0
"""Native table detection on PDFium vector paths and glyph geometry.

Ruled tables follow the edge -> intersection -> cell -> table method documented
by pdfplumber (MIT) and Tabula, applied to PDFium path objects so the file is
never parsed a second time in pure Python. Borderless tables use the same word
alignment ("text") strategy on PDFium words. Tolerances match pdfplumber's
defaults so results stay comparable. See THIRD_PARTY_NOTICES.md.

Coordinates are visible-page top-left points.
"""
from __future__ import annotations

import ctypes
from bisect import bisect_left, bisect_right
from collections import defaultdict
from typing import Callable, Sequence

from ._engine import pdfium_raw

from .paper_columnfix import (
    Glyph, Matrix, Word, _native, _native_addresses, median, multiply, plain_sum, text_block,
    visible_matrix,
)

SNAP = 3.0                  # parallel rules this close share one position
JOIN = 3.0                  # collinear rules with at most this gap become one
INTERSECT = 3.0             # a rule may stop this short of the rule it meets
MIN_EDGE = 3.0              # shorter rules are ignored after merging
ALIGNED = 1.0               # endpoint drift still treated as horizontal/vertical
MAX_PATH_SEGMENTS = 4096    # longer single paths are drawings, maps or charts
MAX_PAGE_SEGMENTS = 250_000
MAX_PAGE_OBJECTS = 100_000  # includes text, images, empty Forms and null handles
# Work limits per page, each far above real documents: a few kilobytes of drawn grid
# can otherwise cost minutes and gigabytes. Exceeding one gives up on the page's tables.
MAX_RULE_CROSSINGS = 100_000
MAX_TABLE_STEPS = 4_000_000  # per stage: crossing tests, cell search, glyph assignment

Edge = tuple[float, float, float]           # (position, start, end)
Cell = tuple[float, float, float, float]    # (x0, top, x1, bottom)


class TooComplex(Exception):
    """The page's rules or cells exceed a table detection work limit."""


def _add_rule(start, end, horizontal: list[Edge], vertical: list[Edge]) -> None:
    (x0, y0), (x1, y1) = start, end
    if abs(y0 - y1) <= ALIGNED < abs(x1 - x0):
        horizontal.append(((y0 + y1) / 2, min(x0, x1), max(x0, x1)))
    elif abs(x0 - x1) <= ALIGNED < abs(y1 - y0):
        vertical.append(((x0 + x1) / 2, min(y0, y1), max(y0, y1)))


def _path_objects(page, visible: Matrix):
    """Yield ``(raw path handle, parent space -> visible matrix)``, Form XObjects included.

    Uses raw PDFium handles: vector-heavy pages hold thousands of paths, and a
    Python wrapper object per path costs more than reading the path itself.
    PDFium reports a nested object's bounds and matrix in its form's space.
    """
    get_type = pdfium_raw.FPDFPageObj_GetType
    path_type, form_type = pdfium_raw.FPDF_PAGEOBJ_PATH, pdfium_raw.FPDF_PAGEOBJ_FORM
    remaining = MAX_PAGE_OBJECTS

    def walk(container, is_form: bool, parent: Matrix, depth: int):
        nonlocal remaining
        count = (pdfium_raw.FPDFFormObj_CountObjects(container) if is_form
                 else pdfium_raw.FPDFPage_CountObjects(container))
        if count < 0 or count > remaining:
            raise TooComplex
        remaining -= count  # reserve before fetching or allocating any children
        getter = pdfium_raw.FPDFFormObj_GetObject if is_form else pdfium_raw.FPDFPage_GetObject
        handles = (getter(container, k) for k in range(count))
        for handle in handles:
            if not handle:
                continue
            kind = get_type(handle)
            if kind == path_type:
                yield handle, parent
            elif kind == form_type:
                if depth >= 15:
                    raise TooComplex
                matrix = _matrix(handle)
                if matrix is not None:
                    yield from walk(handle, True, multiply(matrix, parent), depth + 1)

    yield from walk(page.raw, False, visible, 0)


def _matrix(handle) -> Matrix | None:
    raw = pdfium_raw.FS_MATRIX()
    if not pdfium_raw.FPDFPageObj_GetMatrix(handle, raw):
        return None
    return (raw.a, raw.b, raw.c, raw.d, raw.e, raw.f)


def _segments(handle, count: int, matrix: Matrix, horizontal: list[Edge],
              vertical: list[Edge]) -> None:
    """Exact straight segments of one path, in visible coordinates."""
    get_segment = pdfium_raw.FPDFPath_GetPathSegment
    get_point = pdfium_raw.FPDFPathSegment_GetPoint
    get_type = pdfium_raw.FPDFPathSegment_GetType
    get_close = pdfium_raw.FPDFPathSegment_GetClose
    lineto, moveto = pdfium_raw.FPDF_SEGMENT_LINETO, pdfium_raw.FPDF_SEGMENT_MOVETO
    a, b, c, d, e, f = matrix
    x, y = ctypes.c_float(), ctypes.c_float()
    x_ref, y_ref = ctypes.byref(x), ctypes.byref(y)
    start = previous = None
    for index in range(count):
        segment = get_segment(handle, index)
        if not segment or not get_point(segment, x_ref, y_ref):
            start = previous = None
            continue
        px, py = x.value, y.value
        point = (a * px + c * py + e, b * px + d * py + f)
        kind = get_type(segment)
        if kind == moveto:
            start = point
        elif kind == lineto and previous is not None:
            _add_rule(previous, point, horizontal, vertical)
        previous = point
        if get_close(segment) and start is not None:
            _add_rule(point, start, horizontal, vertical)
            previous = start


PATH_FUNCTIONS = ("FPDFPage_CountObjects", "FPDFPage_GetObject", "FPDFPageObj_GetType",
                  "FPDFFormObj_CountObjects", "FPDFFormObj_GetObject", "FPDFPageObj_GetMatrix",
                  "FPDFPath_CountSegments", "FPDFPath_GetDrawMode", "FPDFPath_GetPathSegment",
                  "FPDFPathSegment_GetPoint", "FPDFPathSegment_GetType",
                  "FPDFPathSegment_GetClose")


def ruling_edges(page, *, transform: Matrix | None = None) -> tuple[list[Edge], list[Edge], bool]:
    """Exact horizontal and vertical path segments; True when over the page budget.

    Every visible path is read in full, and every segment counts against the page
    budget. Paths are not cached by shape: two paths with the same size and end
    points can still differ inside, and reading them is the only way to tell.
    The native core reads them without a Python call per segment.
    """
    visible = visible_matrix(page)
    if transform is not None:
        visible = multiply(visible, transform)
    addresses = _native_addresses(PATH_FUNCTIONS) if _native is not None else None
    if addresses is not None:
        kinds = (pdfium_raw.FPDF_PAGEOBJ_PATH, pdfium_raw.FPDF_PAGEOBJ_FORM,
                 pdfium_raw.FPDF_SEGMENT_LINETO, pdfium_raw.FPDF_SEGMENT_MOVETO)
        return _native.path_rules(ctypes.cast(page.raw, ctypes.c_void_p).value, visible,
                                  addresses, kinds, MAX_PATH_SEGMENTS, MAX_PAGE_SEGMENTS, ALIGNED,
                                  MAX_PAGE_OBJECTS)
    return _python_ruling_edges(page, visible)


def _python_ruling_edges(page, visible: Matrix) -> tuple[list[Edge], list[Edge], bool]:
    try:
        return _python_ruling_edges_unchecked(page, visible)
    except TooComplex:
        return [], [], True


def _python_ruling_edges_unchecked(page, visible: Matrix) -> tuple[list[Edge], list[Edge], bool]:
    horizontal: list[Edge] = []
    vertical: list[Edge] = []
    count_segments = pdfium_raw.FPDFPath_CountSegments
    get_mode = pdfium_raw.FPDFPath_GetDrawMode
    get_segment = pdfium_raw.FPDFPath_GetPathSegment
    get_point = pdfium_raw.FPDFPathSegment_GetPoint
    get_type = pdfium_raw.FPDFPathSegment_GetType
    lineto = pdfium_raw.FPDF_SEGMENT_LINETO
    fill, stroke, x, y = ctypes.c_int(), ctypes.c_int(), ctypes.c_float(), ctypes.c_float()
    fill_ref, stroke_ref, x_ref, y_ref = (ctypes.byref(v) for v in (fill, stroke, x, y))
    budget = MAX_PAGE_SEGMENTS
    for handle, parent in _path_objects(page, visible):
        count = count_segments(handle)
        if count < 2 or count > MAX_PATH_SEGMENTS:
            continue
        if get_mode(handle, fill_ref, stroke_ref) and not fill.value and not stroke.value:
            continue  # Neither filled nor stroked: invisible.
        matrix = _matrix(handle)
        if matrix is None:
            continue
        budget -= count
        if budget < 0:
            return [], [], True
        a, b, c, d, e, f = multiply(matrix, parent)
        if count == 2:
            # The common single line (move + line): read both points directly.
            first, second = get_segment(handle, 0), get_segment(handle, 1)
            if first and second and get_point(first, x_ref, y_ref):
                px, py = x.value, y.value
                if get_point(second, x_ref, y_ref) and get_type(second) == lineto:
                    _add_rule((a * px + c * py + e, b * px + d * py + f),
                              (a * x.value + c * y.value + e, b * x.value + d * y.value + f),
                              horizontal, vertical)
            continue
        _segments(handle, count, (a, b, c, d, e, f), horizontal, vertical)
    return horizontal, vertical, False


def _cluster(items: Sequence, key: Callable, tolerance: float) -> list[list]:
    """Group items whose sorted key values chain within ``tolerance``."""
    ordered = sorted(items, key=key)
    groups: list[list] = []
    last = None
    for item in ordered:
        value = key(item)
        if groups and value <= last + tolerance:
            groups[-1].append(item)
        else:
            groups.append([item])
        last = value
    return groups


def merge_edges(edges: Sequence[Edge]) -> list[Edge]:
    """Snap parallel rules to a shared position, join collinear ones, drop short ones."""
    merged: list[Edge] = []
    for group in _cluster([e for e in edges if e[2] - e[1] >= ALIGNED], lambda e: e[0], SNAP):
        position = plain_sum(e[0] for e in group) / len(group)
        current = None
        for _position, start, end in sorted(group, key=lambda e: (e[1], e[2])):
            if current is not None and start <= current[1] + JOIN:
                current[1] = max(current[1], end)
            else:
                if current is not None:
                    merged.append((position, current[0], current[1]))
                current = [start, end]
        merged.append((position, current[0], current[1]))
    return [edge for edge in merged if edge[2] - edge[1] >= MIN_EDGE]


def _intersections(horizontal: Sequence[Edge], vertical: Sequence[Edge]) -> dict:
    """Crossing points -> (vertical rule ids, horizontal rule ids) through them."""
    rows = sorted(horizontal)
    tops = [edge[0] for edge in rows]
    points: dict[tuple[float, float], tuple[set, set]] = {}
    steps = MAX_TABLE_STEPS
    for v_id, (x, top, bottom) in enumerate(vertical):
        first, last = bisect_left(tops, top - INTERSECT), bisect_right(tops, bottom + INTERSECT)
        steps -= last - first
        if steps < 0:
            raise TooComplex
        for h_id in range(first, last):
            y, x0, x1 = rows[h_id]
            if x0 - INTERSECT <= x <= x1 + INTERSECT:
                v_ids, h_ids = points.setdefault((x, y), (set(), set()))
                v_ids.add(v_id)
                h_ids.add(h_id)
        if len(points) > MAX_RULE_CROSSINGS:
            raise TooComplex
    return points


def _cells(points: dict) -> list[Cell]:
    """Smallest rectangles whose four corners are joined by rules."""
    below: dict[float, list[float]] = defaultdict(list)
    right: dict[float, list[float]] = defaultdict(list)
    for x, y in points:
        below[x].append(y)
        right[y].append(x)
    for values in (*below.values(), *right.values()):
        values.sort()
    cells: list[Cell] = []
    steps = MAX_TABLE_STEPS
    for (x, y), (v_ids, h_ids) in sorted(points.items()):
        column, row = below[x], right[y]
        found = None
        for bottom in column[bisect_right(column, y):]:
            steps -= 1
            corner_v, corner_h = points[(x, bottom)]
            if not v_ids & corner_v:
                continue
            for x1 in row[bisect_right(row, x):]:
                steps -= 1
                if steps < 0:
                    raise TooComplex
                top_v, top_h = points[(x1, y)]
                if not h_ids & top_h:
                    continue
                opposite = points.get((x1, bottom))
                if opposite and opposite[0] & top_v and opposite[1] & corner_h:
                    found = (x, y, x1, bottom)
                    break
            if found:
                break
        if found:
            cells.append(found)
        if steps < 0:
            raise TooComplex
    return cells


def _group_cells(cells: Sequence[Cell]) -> list[list[Cell]]:
    """Tables are cells connected through shared corners; single cells are frames."""
    parent = list(range(len(cells)))

    def find(item: int) -> int:
        while parent[item] != item:
            parent[item] = parent[parent[item]]
            item = parent[item]
        return item

    owner: dict[tuple[float, float], int] = {}
    for index, (x0, top, x1, bottom) in enumerate(cells):
        for corner in ((x0, top), (x0, bottom), (x1, top), (x1, bottom)):
            if corner in owner:
                parent[find(index)] = find(owner[corner])
            else:
                owner[corner] = index
    groups: dict[int, list[Cell]] = defaultdict(list)
    for index, cell in enumerate(cells):
        groups[find(index)].append(cell)
    tables = [group for group in groups.values() if len(group) > 1]
    return sorted(tables, key=lambda group: min((cell[1], cell[0]) for cell in group))


def find_cell_groups(horizontal: Sequence[Edge], vertical: Sequence[Edge], *, side_support=None) -> list[list[Cell]]:
    """Cell groups of the tables these rules draw; raises TooComplex past the work limits."""
    horizontal, vertical = merge_edges(horizontal), merge_edges(vertical)
    if not horizontal or not vertical:
        return []
    vertical = _open_outer_edges(horizontal, vertical, _support=side_support)
    return _group_cells(_cells(_intersections(horizontal, vertical)))


def _open_outer_edges(horizontal, vertical, *, _open=False, _budget=MAX_TABLE_STEPS, _support=None):
    """Continue a header's outer rule along repeated, aligned row endpoints.

    Open-sided shaded tables often draw the outer verticals only in the header.
    An existing vertical needs three horizontal endpoints. A fully open side
    needs five long aligned rows and two complete interior dividers. Both paths
    share the stage work limit. New side inferences also require compact native
    row-label evidence; no expected cell text is consulted.
    """
    result = list(vertical)
    budget = _budget
    xs = [edge[0] for edge in sorted(vertical)]
    ordered = sorted(vertical)
    if _open:
        if _support is None:
            return vertical
        long = [edge for edge in horizontal if edge[2] - edge[1] >= 80]
        if len(long) > 2000:
            return vertical
        bands = [band for group in _cluster(long, lambda e: e[1], INTERSECT)
                 for band in _cluster(group, lambda e: e[2], INTERSECT)]
    for endpoint in (1, 2):
        for group in bands if _open else _cluster(horizontal, lambda e: e[endpoint], INTERSECT):
            if len(group) < (5 if _open else 3):
                continue
            x = plain_sum(e[endpoint] for e in group) / len(group)
            first, last = bisect_left(xs, x - INTERSECT), bisect_right(xs, x + INTERSECT)
            anchors = ordered[first:last]
            if not anchors and not _open:
                continue
            positions = sorted({e[0] for e in group})
            gaps = [b - a for a, b in zip(positions, positions[1:]) if b - a > SNAP]
            if not gaps:
                continue
            typical = median(gaps)
            inner_left = min(e[1] for e in group) + INTERSECT
            inner_right = max(e[2] for e in group) - INTERSECT
            if _open:
                budget -= len(vertical)
                if budget < 0:
                    raise TooComplex
            interior = [edge for edge in vertical if inner_left < edge[0] < inner_right]
            runs = [[]]
            for y in positions:
                if runs[-1]:
                    previous = runs[-1][-1]
                    budget -= len(interior)
                    if budget < 0:
                        raise TooComplex
                    supported = any(top <= previous + INTERSECT and bottom >= y - INTERSECT
                                    for _x, top, bottom in interior)
                    if y - previous > min(160, typical * 2.5) or not supported:
                        runs.append([])
                runs[-1].append(y)
            for run in runs:
                if len(run) < 3:
                    continue
                budget -= len(anchors)
                if budget < 0:
                    raise TooComplex
                nearby = [anchor for anchor in anchors
                          if min(anchor[2], run[-1]) - max(anchor[1], run[0]) >= MIN_EDGE]
                if _open:
                    supported, budget = _support(group, run, interior, budget)
                    if not supported:
                        continue
                if not nearby:
                    if not _open:
                        continue
                    # A fully open side still needs a repeated rectangular
                    # band and two complete, well-separated interior dividers.
                    # Underlined prose and isolated chart axes do not supply it.
                    top, bottom = run[0], run[-1]
                    budget -= len(group) + len(interior) + len(run)
                    if budget < 0:
                        raise TooComplex
                    positions_in_run = set(run)
                    band = [edge for edge in group if edge[0] in positions_in_run and edge[2] - edge[1] >= 80]
                    if (len({edge[0] for edge in band}) < 5 or not 6 <= typical <= 80
                            or bottom - top > min(400, typical * 12)):
                        continue
                    opposite = [edge[3 - endpoint] for edge in band]
                    if max(opposite) - min(opposite) > INTERSECT:
                        continue
                    outer = median([edge[endpoint] for edge in band])
                    cuts = sorted({vx for vx, vt, vb in interior
                                   if vt <= top + INTERSECT and vb >= bottom - INTERSECT})
                    if (len(cuts) < 2 or cuts[-1] - cuts[0] < 8
                            or not 8 <= min(abs(vx - outer) for vx in cuts) <= min(80, typical * 5)):
                        continue
                    result.append((outer, top, bottom))
                    continue
                top, bottom = run[0], run[-1]
                for vx, vt, vb in nearby:
                    middle_anchor = False
                    if _support is not None and top < vt < vb < bottom and vb - vt >= typical * 2:
                        budget -= len(run)
                        if budget < 0:
                            raise TooComplex
                        middle_anchor = sum(vt - INTERSECT <= y <= vb + INTERSECT for y in run) >= 3
                        if middle_anchor:
                            middle_anchor, budget = _support(group, run, interior, budget)
                    if (min(vb, bottom) - max(vt, top) >= MIN_EDGE
                            and max(vt - top, bottom - vb) <= min(120, typical * 6)
                            and (abs(vt - top) <= INTERSECT or abs(vb - bottom) <= INTERSECT
                                 or middle_anchor)):
                        result.append((vx, min(top, vt), max(bottom, vb)))
    result = merge_edges(result)
    return result if _open or _support is None else _open_outer_edges(
        horizontal, result, _open=True, _budget=budget, _support=_support)


def cell_rows(cells: Sequence[Cell], glyphs: Sequence[Glyph], raw: Sequence[str],
              taken: frozenset[int] | set[int] = frozenset(), budget: list[int] | None = None,
              owners: dict | None = None
              ) -> tuple[list[list[str | None]], set[int]]:
    """Text grid, plus the char indices of the glyphs it used.

    One row per distinct cell top, one column per distinct cell left; a position
    covered by a merged cell is None. A glyph belongs to the first cell containing
    its centre, so overlapping cells never repeat text, and glyphs in ``taken``
    (used by another table) are skipped. ``budget`` holds the steps left for the
    page's tables (MAX_TABLE_STEPS when None); TooComplex is raised when it runs out.
    Optional ``owners`` receives each cell's exact glyph list for the word API;
    it is transient and is never attached to serialized cells.
    """
    left = min(cell[0] for cell in cells)
    top = min(cell[1] for cell in cells)
    right = max(cell[2] for cell in cells)
    bottom = max(cell[3] for cell in cells)
    inside = sorted((g for g in glyphs
                     if left <= (g.x0 + g.x1) / 2 < right and top <= g.cy < bottom),
                    key=lambda g: g.cy)
    centers = [g.cy for g in inside]
    texts: dict[tuple[float, float], str] = {}
    used: set[int] = set()
    budget = [MAX_TABLE_STEPS] if budget is None else budget
    for x0, y0, x1, y1 in cells:
        first, last = bisect_left(centers, y0), bisect_left(centers, y1)
        budget[0] -= last - first
        if budget[0] < 0:
            raise TooComplex
        members = [g for g in inside[first:last]
                   if x0 <= (g.x0 + g.x1) / 2 < x1 and g.index not in taken
                   and g.index not in used]
        used.update(g.index for g in members)
        if owners is not None:
            owners[x0, y0] = members
        texts[(x0, y0)] = text_block(members, raw) if members else ""
    tops = sorted({cell[1] for cell in cells})
    lefts = sorted({cell[0] for cell in cells})
    return [[texts.get((x, y)) for x in lefts] for y in tops], used


def cell_spans(cells: Sequence[Cell]) -> list[tuple[int, int, int, int]]:
    """``(row, column, row_span, column_span)`` of each cell in the grid of cell_rows.

    Row and column lines are the distinct cell tops and lefts, so a cell spans the
    grid lines that start inside it.
    """
    tops = sorted({cell[1] for cell in cells})
    lefts = sorted({cell[0] for cell in cells})
    spans = []
    for x0, y0, x1, y1 in cells:
        row, column = bisect_left(tops, y0), bisect_left(lefts, x0)
        spans.append((row, column, bisect_left(tops, y1) - row, bisect_left(lefts, x1) - column))
    return spans


def cells_bbox(cells: Sequence[Cell]) -> tuple[float, float, float, float]:
    return (min(c[0] for c in cells), min(c[1] for c in cells),
            max(c[2] for c in cells), max(c[3] for c in cells))


def _overlaps(a: Cell, b: Cell) -> bool:
    width = min(a[2], b[2]) - max(a[0], b[0])
    height = min(a[3], b[3]) - max(a[1], b[1])
    return width >= 0 and height >= 0 and width + height > 0


def text_edges(words: Sequence[Word]) -> tuple[list[Edge], list[Edge]]:
    """Virtual rules from word alignment, for tables drawn without lines.

    Text rows are bounded by rules at their tops and bottoms, with one rule in the
    middle of each gap between two rows, so the grid has one row per text row and
    no empty rows between them. Every left, right or centre alignment shared by at
    least three words contributes a column rule.
    """
    if not words:
        return [], []
    boxes = [(w.bbox.x0, w.bbox.y0, w.bbox.x1, w.bbox.y1) for w in words]
    rows = [cells_bbox(group) for group in _cluster(boxes, lambda b: b[1], 1.0)]
    min_x0 = min(row[0] for row in rows)
    max_x1 = max(row[2] for row in rows)
    positions = [rows[0][1]]
    for upper, lower in zip(rows, rows[1:]):
        if upper[3] <= lower[1]:
            positions.append((upper[3] + lower[1]) / 2)
        else:  # Rows that overlap keep both rules.
            positions += [upper[3], lower[1]]
    positions.append(rows[-1][3])
    horizontal = [(y, min_x0, max_x1) for y in positions]
    clusters = (_cluster(boxes, lambda b: b[0], 1.0) + _cluster(boxes, lambda b: b[2], 1.0)
                + _cluster(boxes, lambda b: (b[0] + b[2]) / 2, 1.0))
    columns: list[Cell] = []
    for group in sorted((g for g in clusters if len(g) >= 3), key=len, reverse=True):
        bbox = cells_bbox(group)
        if not any(_overlaps(bbox, kept) for kept in columns):
            columns.append(bbox)
    if not columns:
        return horizontal, []
    columns.sort(key=lambda bbox: bbox[0])
    top = min(column[1] for column in columns)
    bottom = max(column[3] for column in columns)
    vertical = [(column[0], top, bottom) for column in columns]
    vertical.append((max(column[2] for column in columns), top, bottom))
    return horizontal, vertical
