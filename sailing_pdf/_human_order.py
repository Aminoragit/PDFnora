# SPDX-License-Identifier: Apache-2.0
"""Small deterministic THR adaptation for PDF/OCR elements.

Provenance: the project owner's True Human Reading manuscript, sections 4.2-4.6
and Appendix A, and experiments/run_eval.py at e1cd329, used at their request.
This implementation consumes boxes and original payload IDs only. It imports
none of the evaluation harness's PDF, array, OCR-server or VLM dependencies.
"""
from __future__ import annotations

import re
from bisect import bisect_right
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


def _rows(entries):
    """THR visual rows, with a height-ratio guard and position before numbering."""
    rows = []
    for entry in sorted(entries, key=lambda e: (e.bbox.center_y, e.bbox.x0, e.key)):
        if rows:
            anchor = rows[-1][0].bbox
            small = max(1, min(anchor.height, entry.bbox.height))
            large = max(anchor.height, entry.bbox.height)
            if (large <= small * 1.8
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


def _anchor_numbers(entries):
    """Tie isolated number fragments to a nearby title without changing text."""
    anchors = {}
    if len(entries) > 512:
        return anchors  # Bound this optional nearest-neighbor step.
    for entry in entries:
        if (entry.kind != "text" or len(entry.text.strip()) > 2 or _number(entry.text) == 1000
                or entry.bbox.width > 35 or entry.bbox.height > 32):
            continue
        candidates = [other for other in entries if other.key != entry.key and other.kind == "text"
                      and len(other.text.strip()) > 2
                      and abs(other.bbox.center_y - entry.bbox.center_y)
                      <= max(4, min(entry.bbox.height, other.bbox.height) * 0.6)
                      and 0 <= other.bbox.x0 - entry.bbox.x1 <= max(18, entry.bbox.height * 2)]
        if candidates:
            anchors[entry.key] = min(candidates, key=lambda e: e.bbox.x0).key
    return anchors


def order_elements(elements, width, height, *, horizontal=(), vertical=(), containers=()):
    """Return an exact permutation and contiguous zone paths; never create text.

    Hierarchy: divider zones -> spanning headers -> columns -> leaf visual rows.
    Explicit container borders override incidental whitespace inside a panel.
    Depth and optional pairwise work are bounded; normal sorting is O(n log n).
    """
    elements = list(elements)
    if len({e.key for e in elements}) != len(elements):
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
        attached[target].append(next(e for e in elements if e.key == key))
    entries = [e for e in elements if e.key not in number_anchors]

    def emit(region, path):
        for entry in _rows(region):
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
        headers = [e for e in region if e.kind == "text"
                   and e.bbox.width >= bounds.width * 0.68
                   and e.bbox.height <= max(44, height * 0.12)
                   # A wide instruction beside input labels is still one column.
                   # Its text box must reach the other column's starts before it
                   # can split that column's flow as a spanning heading.
                   and sum(other.bbox.x0 > e.bbox.x1 + max(5, width * .008)
                           for other in narrow) < 2] if len(narrow) >= 4 else []
        if headers:
            header = min(headers, key=lambda e: e.bbox.y0)
            above = [e for e in region if e.key != header.key and e.bbox.center_y < header.bbox.center_y]
            below = [e for e in region if e.key != header.key and e.bbox.center_y >= header.bbox.center_y]
            visit(above, path + ".band:0", depth + 1)
            emit([header], path + ".header")
            visit(below, path + ".band:1", depth + 1)
            return
        # Visible vertical rules take precedence over a weak center estimate.
        for x in vertical:
            left = [e for e in region if (e.bbox.x0 + e.bbox.x1) / 2 < x]
            right = [e for e in region if (e.bbox.x0 + e.bbox.x1) / 2 >= x]
            if len(left) >= 2 and len(right) >= 2 and bounds.x0 < x < bounds.x1:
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
