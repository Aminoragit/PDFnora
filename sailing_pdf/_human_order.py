# SPDX-License-Identifier: Apache-2.0
"""Small deterministic THR adaptation for PDF/OCR elements.

Provenance: the project owner's True Human Reading manuscript, sections 4.2-4.6
and Appendix A, and experiments/run_eval.py at e1cd329, used at their request.
This implementation consumes boxes and original payload IDs only. It imports
none of the evaluation harness's PDF, array, OCR-server or VLM dependencies.
"""
from __future__ import annotations

import math
import re
from bisect import bisect_left, bisect_right
from dataclasses import dataclass

from .paper_columnfix import Box, median, union_box

STRATEGY = "thr-hierarchical-1"
MAX_ELEMENTS = 10_000
MAX_DEPTH = 8
_NUMBER = re.compile(r"^\s*(?:([1-9])(?:[.)]|\s|$)|([①-⑳]))")


@dataclass(frozen=True)
class Element:
    key: int
    bbox: Box
    text: str = ""
    kind: str = "text"


@dataclass(frozen=True)
class HumanOrder:
    keys: tuple[int, ...]
    paths: tuple[str, ...]
    warnings: tuple[str, ...]


def _number(text):
    match = _NUMBER.match(text)
    if match:
        return int(match[1]) if match[1] else ord(match[2]) - ord("①") + 1
    return 1000


def _rows(entries, *, top_aligned=False):
    """THR visual rows, with a height-ratio guard and position before numbering."""
    rows = []
    for entry in sorted(entries, key=lambda e: (e.bbox.center_y, e.bbox.x0, e.key)):
        if rows:
            anchor = rows[-1][0].bbox
            small = max(1, min(anchor.height, entry.bbox.height))
            large = max(anchor.height, entry.bbox.height)
            same_top = (top_aligned and large <= small * 3
                        and abs(entry.bbox.y0 - anchor.y0) <= max(1, small * .2))
            if (same_top or large <= small * 1.8
                    and abs(entry.bbox.center_y - anchor.center_y) <= max(4, 0.6 * small)):
                rows[-1].append(entry)
                continue
        rows.append([entry])
    return [entry for row in rows for entry in
            sorted(row, key=lambda e: (e.bbox.x0, _number(e.text), e.key))]


def _gap(entries, axis):
    start, end = ("x0", "x1") if axis == "x" else ("y0", "y1")
    ordered = sorted(entries, key=lambda e: getattr(e.bbox, start))
    reach = getattr(ordered[0].bbox, end)
    best, position = 0.0, 0
    for i, entry in enumerate(ordered[1:], 1):
        distance = getattr(entry.bbox, start) - reach
        if distance > best:
            best, position = distance, i
        reach = max(reach, getattr(entry.bbox, end))
    return best, ordered[:position], ordered[position:]


def _center_columns(entries, bounds):
    # Center clusters remain useful when OCR boxes spill over a clean gutter.
    narrow = [e for e in entries if e.bbox.width < bounds.width * 0.68]
    if len(narrow) < 4:
        return None
    ordered = sorted(narrow, key=lambda e: (e.bbox.x0 + e.bbox.x1) / 2)
    clusters = [[ordered[0]]]
    threshold = max(24, bounds.width * 0.065)
    for entry in ordered[1:]:
        previous = clusters[-1][-1]
        if (entry.bbox.x0 + entry.bbox.x1 - previous.bbox.x0 - previous.bbox.x1) / 2 > threshold:
            clusters.append([])
        clusters[-1].append(entry)
    if not 2 <= len(clusters) <= 4 or sum(len(c) >= 2 for c in clusters) < 2:
        return None
    starts = [median([e.bbox.x0 for e in group]) for group in clusters]
    if any(right - left < max(12, bounds.width * 0.10) for left, right in zip(starts, starts[1:])):
        return None  # Ragged line lengths in one column are not new columns.
    centers = [median([(e.bbox.x0 + e.bbox.x1) / 2 for e in group]) for group in clusters]
    groups = [[] for _ in centers]
    for entry in entries:
        cx = (entry.bbox.x0 + entry.bbox.x1) / 2
        group = min(range(len(centers)), key=lambda i: abs(cx - centers[i]))
        groups[group].append(entry)
    return groups


def _supported_starts(entries):
    """Outer starts supported by two boxes each, in one scan.

    A single centered footer or a short indented tail is not a second column.
    Repeated equal starts count separately, just as in the header side guard.
    """
    left = second_left = float('inf')
    right = second_right = float('-inf')
    for entry in entries:
        start = entry.bbox.x0
        if start <= left:
            second_left, left = left, start
        elif start < second_left:
            second_left = start
        if start >= right:
            second_right, right = right, start
        elif start > second_right:
            second_right = start
    return second_left, second_right


def _rule_edges(positions, width, height):
    """Cut candidates from raster rule hints: the edges of each run of ink columns.

    A hint marks one ink-dense pixel column, so a filled picture, map or colour
    bar arrives as a run of adjacent columns. Its interior separates nothing;
    only a run's edges (one position for a thin rule) can bound text.
    """
    link = max(width, height) / 400
    runs = []
    for x in sorted(x for x in positions if math.isfinite(x)):
        if runs and x - runs[-1][1] <= link:
            runs[-1][1] = x
        else:
            runs.append([x, x])
    return [x for first, last in runs for x in ((first,) if last == first else (first, last))]


def _anchor_numbers(entries):
    """Tie isolated number fragments to a nearby title without changing text."""
    anchors = {}
    if len(entries) > 512:
        return anchors  # Bound this optional nearest-neighbor step.
    numbers = [entry for entry in entries if entry.kind == 'text'
               and len(entry.text.strip()) <= 2 and _number(entry.text) != 1000
               and entry.bbox.width <= 35 and entry.bbox.height <= 32
               and math.isfinite(entry.bbox.x1)]
    if not numbers:
        return anchors
    # Stable x sorting preserves the original first-candidate rule on equal
    # starts. Only starts in the number's right-hand window can qualify.
    targets = sorted((other for other in entries if other.kind == 'text'
                      and len(other.text.strip()) > 2 and math.isfinite(other.bbox.x0)),
                     key=lambda other: other.bbox.x0)
    starts = [other.bbox.x0 for other in targets]
    for entry in numbers:
        right = entry.bbox.x1
        span = max(18, entry.bbox.height * 2)
        # Widen by one float step, then apply the original subtraction test:
        # addition/subtraction can round differently at the inclusive boundary.
        first = bisect_left(starts, math.nextafter(right, -math.inf))
        last = bisect_right(starts, math.nextafter(right + span, math.inf))
        for index in range(first, last):
            other = targets[index]
            if (other.key != entry.key
                    and abs(other.bbox.center_y - entry.bbox.center_y)
                    <= max(4, min(entry.bbox.height, other.bbox.height) * 0.6)
                    and 0 <= other.bbox.x0 - right <= span):
                anchors[entry.key] = other.key
                break
    return anchors


def order_elements(elements, width, height, *, horizontal=(), vertical=(), containers=(), row_containers=()):
    """Return an exact permutation and contiguous zone paths; never create text.

    Hierarchy: divider zones -> spanning headers -> columns -> leaf visual rows.
    Explicit container borders override incidental whitespace inside a panel.
    Depth and optional pairwise work are bounded; normal sorting is O(n log n).
    """
    elements = list(elements)
    by_key = {e.key: e for e in elements}
    if len(by_key) != len(elements):
        raise ValueError("reading_order_duplicate_id")
    if not elements:
        return HumanOrder((), (), ())
    if len(elements) > MAX_ELEMENTS:
        ordered = sorted(elements, key=lambda e: (e.bbox.y0, e.bbox.x0, e.key))
        return HumanOrder(tuple(e.key for e in ordered), ("root.budget",) * len(ordered),
                          ("reading_order_budget_exceeded",))
    output, paths, warnings = [], [], []
    number_anchors = _anchor_numbers(elements)
    attached = {target: [] for target in number_anchors.values()}
    for key, target in number_anchors.items():
        attached[target].append(by_key[key])
    del by_key  # Do not retain the lookup through recursive region analysis.
    entries = [e for e in elements if e.key not in number_anchors]
    rules = _rule_edges(vertical, width, height)

    def emit(region, path, *, top_aligned=False):
        if top_aligned:
            labels = [entry for entry in region if entry.kind == 'axis_label']
            # A plot's heading precedes its vertical unit label; numerical
            # ticks above the label's top are still part of the plot body.
            top = min((entry.bbox.y0 for entry in labels), default=-1)
            headings = [entry for entry in region if entry.kind != 'axis_label'
                        and entry.bbox.y1 < top and entry.bbox.width >= entry.bbox.height * 3
                        and sum(char.isalpha() for char in entry.text) >= 2]
            leading = {entry.key for entry in (*headings, *labels)}
            ordered = [*_rows(headings), *sorted(labels, key=lambda entry: entry.bbox.x0),
                       *_rows([entry for entry in region if entry.key not in leading], top_aligned=True)]
        else:
            ordered = _rows(region)
        for entry in ordered:
            for fragment in sorted(attached.get(entry.key, ()), key=lambda e: _number(e.text)):
                output.append(fragment.key)
                paths.append(path)
            output.append(entry.key)
            paths.append(path)

    def visit(region, path, depth=0):
        if not region:
            return
        if len(region) <= 2 or depth >= MAX_DEPTH:
            emit(region, path + ".leaf")
            return
        bounds = union_box([e.bbox for e in region])
        # Strong horizontal rules split major zones even when an OCR box crosses.
        dividers = [y for y in horizontal if bounds.y0 < y < bounds.y1
                    and sum(e.bbox.y0 < y < e.bbox.y1 for e in region) <= len(region) * 0.20]
        if dividers:
            # Many form sections must not consume the nesting budget one rule
            # at a time, leaving later sections in raw row order.
            cuts = sorted(set(dividers))
            zones = [[] for _ in range(len(cuts) + 1)]
            for entry in region:
                zones[bisect_right(cuts, entry.bbox.center_y)].append(entry)
            populated = [zone for zone in zones if zone]
            if len(populated) >= 2:
                for i, zone in enumerate(populated):
                    visit(zone, path + f".zone:{i}", depth + 1)
                return
        # A spanning header separates the independent column flows above/below.
        narrow = [e for e in region if e.bbox.width < bounds.width * 0.62]
        start_left, start_right = _supported_starts(narrow)
        # Ragged ends of one prose column supply many short boxes too. Require
        # separated starts with two supporting boxes on each side before a wide
        # line can split independent column flows. Use the same minimum start
        # separation as the center-column fallback.
        column_starts = (len(narrow) >= 4
                         and start_right - start_left >= max(12, bounds.width * .10))
        headers = [e for e in region if e.kind == "text"
                   and e.bbox.width >= bounds.width * 0.68
                   and e.bbox.height <= max(44, height * 0.12)] if column_starts else []
        if len(headers) == 1:
            # Keep the single-candidate path to one scan.
            edge = headers[0].bbox.x1 + max(5, width * .008)
            if sum(other.bbox.x0 > edge for other in narrow) >= 2:
                headers = []
        elif headers:
            # A wide instruction beside two right-hand starts is not a header.
            # Count < 2 is equivalent to the cut reaching the second-rightmost
            # start. Compute it once instead of rescanning for every candidate.
            margin = max(5, width * .008)
            # NaN starts do not count in the original comparison; the scan above
            # ignores them too. A NaN cut keeps the original zero-count result.
            headers = [e for e in headers if not e.bbox.x1 + margin < start_right]
        if headers:
            header = min(headers, key=lambda e: e.bbox.y0)
            above = [e for e in region if e.key != header.key and e.bbox.center_y < header.bbox.center_y]
            below = [e for e in region if e.key != header.key and e.bbox.center_y >= header.bbox.center_y]
            visit(above, path + ".band:0", depth + 1)
            emit([header], path + ".header")
            visit(below, path + ".band:1", depth + 1)
            return
        # Visible vertical rules take precedence over a weak center estimate.
        # A rule hint has no vertical extent. It separates two sides only where
        # both hold text, and only if no box crosses it there (beyond a small
        # OCR spill); a title above or a caption below may still span it.
        spill = max(2, width * .004)
        for x in rules:
            if not bounds.x0 < x < bounds.x1:
                continue
            left = [e for e in region if (e.bbox.x0 + e.bbox.x1) / 2 < x]
            right = [e for e in region if (e.bbox.x0 + e.bbox.x1) / 2 >= x]
            if len(left) < 2 or len(right) < 2:
                continue
            top = max(min(e.bbox.y0 for e in left), min(e.bbox.y0 for e in right))
            bottom = min(max(e.bbox.y1 for e in left), max(e.bbox.y1 for e in right))
            if top < bottom and not any(e.bbox.x0 < x - spill and e.bbox.x1 > x + spill
                                        and e.bbox.y1 > top and e.bbox.y0 < bottom for e in region):
                visit(left, path + ".col:0", depth + 1)
                visit(right, path + ".col:1", depth + 1)
                return
        xgap, left, right = _gap(region, "x")
        ygap, above, below = _gap(region, "y")
        if (xgap >= max(5, width * 0.008)
                and all(any(e.kind != "text" or any(c.isalnum() for c in e.text)
                            for e in group) for group in (left, right))):
            visit(left, path + ".col:0", depth + 1)
            visit(right, path + ".col:1", depth + 1)
            return
        columns = _center_columns(region, bounds)
        if columns:
            warnings.append("reading_order_center_split")
            for column, group in enumerate(columns):
                visit(group, path + f".col:{column}", depth + 1)
            return
        if ygap >= max(4, height * 0.006):
            visit(above, path + ".band:0", depth + 1)
            visit(below, path + ".band:1", depth + 1)
            return
        # A final relaxed cut may cross at most 20% of boxes (THR Appendix A).
        centers = sorted((e.bbox.x0 + e.bbox.x1) / 2 for e in region)
        gaps = sorted(((b - a, (a + b) / 2) for a, b in zip(centers, centers[1:])), reverse=True)
        if gaps and gaps[0][0] >= max(24, width * 0.065):
            _distance, cut = gaps[0]
            crossing = sum(e.bbox.x0 < cut < e.bbox.x1 for e in region)
            left = [e for e in region if (e.bbox.x0 + e.bbox.x1) / 2 < cut]
            right = [e for e in region if (e.bbox.x0 + e.bbox.x1) / 2 >= cut]
            if crossing <= len(region) * 0.20 and left and right:
                warnings.append("reading_order_relaxed_split")
                visit(left, path + ".col:0", depth + 1)
                visit(right, path + ".col:1", depth + 1)
                return
        emit(region, path + ".leaf")

    # Container assignment is bounded and never absorbs/discards meaningful text.
    panels = []
    if 2 <= len(containers) <= 32 and len(entries) <= 1000:
        groups, remaining = [[] for _ in containers], []
        for entry in entries:
            cx, cy = (entry.bbox.x0 + entry.bbox.x1) / 2, entry.bbox.center_y
            owners = [i for i, box in enumerate(containers)
                      if box.x0 <= cx <= box.x1 and box.y0 <= cy <= box.y1]
            if len(owners) == 1:
                groups[owners[0]].append(entry)
            else:
                remaining.append(entry)
        if sum(len(group) >= 2 for group in groups) >= 2:
            panels = [(box, group) for box, group in zip(containers, groups) if group]
            # Full-width titles outside panels are emitted before the panel body.
            top = min(box.y0 for box, _group in panels)
            visit([e for e in remaining if e.bbox.center_y < top], "root.header")
            # Major zones apply to panels too: x-first sorting would visit the
            # bottom-left panel before the top-right panel across a strong rule.
            panel_order = order_elements(
                [Element(i, box, kind="panel") for i, (box, _group) in enumerate(panels)],
                width, height, horizontal=horizontal, vertical=vertical)
            for i in panel_order.keys:
                if panels[i][0] in row_containers:
                    # Axis tick labels form rows inside a verified plot. Their
                    # repeated x starts must not create cross-plot prose columns.
                    emit(panels[i][1], f"root.panel:{i}.rows", top_aligned=True)
                else:
                    visit(panels[i][1], f"root.panel:{i}")
            visit([e for e in remaining if e.bbox.center_y >= top], "root.notes")
    if not panels:
        visit(entries, "root")
    # Output contract: a permutation, and no re-entry into an already completed leaf.
    if len(output) != len(elements) or set(output) != {e.key for e in elements}:
        raise RuntimeError("reading_order_invalid")
    completed, previous = set(), None
    for path in paths:
        if path != previous:
            if path in completed:
                raise RuntimeError("reading_order_zone_reentered")
            if previous is not None:
                completed.add(previous)
            previous = path
    return HumanOrder(tuple(output), tuple(paths), tuple(dict.fromkeys(warnings)))
