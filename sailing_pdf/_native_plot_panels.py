# SPDX-License-Identifier: Apache-2.0
"""Read explicitly lettered native panels within evidenced vector backgrounds."""
from __future__ import annotations

import re

from .paper_columnfix import Box, _get_lines, _side_paragraphs, paragraph_blocks, plain_sum


def markers(glyphs, chars):
    if not 100 <= len(glyphs) <= 20000 or len(chars) > 100000:
        return None
    source = ''.join(c if len(c) == 1 else '\0' for c in chars)
    matches = []
    for match in re.finditer(r'(?<!\w)([a-h])\) (?=[A-Z])', source):
        matches.append(match)
        if len(matches) > 8:
            return None
    if not 3 <= len(matches) <= 8:
        return None
    markers = sorted(m.group(1) for m in matches)
    if markers != list('abcdefgh'[:len(matches)]):
        return None
    index = {g.index: g for g in glyphs}
    anchors = [(m.group(1), index.get(m.start())) for m in matches]
    if any(g is None or not g.upright for _, g in anchors):
        return None
    return anchors


def layout(page, glyphs, chars, settings, curves=None, _work=None):
    anchors = markers(glyphs, chars)
    if anchors is None:
        return None
    if curves is None:
        from ._native_curved_lines import find
        curves = find(glyphs, chars)
    from ._native_panels import _filled_boxes
    boxes = _filled_boxes(page)
    if not boxes or len(boxes) * len(anchors) > 1024:
        return None
    panels = []
    for marker, anchor in sorted(anchors):
        candidates = [b for b in boxes if b.width >= 60 and b.height >= 35
                      and b.x0 <= anchor.x0 <= b.x0 + b.width * .22
                      and b.y0 <= anchor.cy <= b.y0 + min(24, b.height * .25)]
        if not candidates:
            return None
        panels.append((marker, anchor, max(candidates, key=lambda b: b.width * b.height)))
    for i, (_, _, box) in enumerate(panels):
        if any(min(box.x1, b.x1) - max(box.x0, b.x0) > 2
               and min(box.y1, b.y1) - max(box.y0, b.y0) > 2 for _, _, b in panels[:i]):
            return None
    outer_right = max(b.x1 for _, _, b in panels)
    containers = []
    for _, _, box in panels:
        left, right = max(0, box.x0 - 24), outer_right + 1
        bottom = box.y1 + min(60, max(12, box.height * .35))
        for _, _, other in panels:
            if other is box:
                continue
            overlap = min(box.y1, other.y1) - max(box.y0, other.y0)
            if overlap > 0:
                if other.x0 >= box.x1:
                    right = min(right, (box.x1 + other.x0) / 2)
                elif other.x1 <= box.x0:
                    left = max(left, (other.x1 + box.x0) / 2)
            if (other.y0 >= box.y1 and min(box.x1, other.x1) - max(box.x0, other.x0)
                    >= min(box.width, other.width) * .5):
                bottom = min(bottom, (box.y1 + other.y0) / 2)
        containers.append(Box(left, box.y0, right, bottom))
    # Legends may extend below their panel background. Keep neighbouring panel
    # columns separate over the whole expanded range, including those legends.
    for i, (_, _, box) in enumerate(panels):
        current = containers[i]
        left, right = current.x0, current.x1
        for j, (_, _, other) in enumerate(panels):
            if i == j or min(current.y1, containers[j].y1) <= max(current.y0, containers[j].y0):
                continue
            if other.x0 >= box.x1:
                right = min(right, (box.x1 + other.x0) / 2)
            elif other.x1 <= box.x0:
                left = max(left, (other.x1 + box.x0) / 2)
        containers[i] = Box(left, current.y0, right, current.y1)
    groups = [[] for _ in panels]
    above, remaining = [], []
    top = min(b.y0 for b in containers)
    for glyph in glyphs:
        cx, cy = (glyph.x0 + glyph.x1) / 2, glyph.cy
        owners = [i for i, b in enumerate(containers) if b.x0 <= cx < b.x1 and b.y0 <= cy < b.y1]
        if len(owners) > 1:
            return None  # Never arbitrarily exchange words between panels.
        if owners:
            groups[owners[0]].append(glyph)
        else:
            (above if cy < top else remaining).append(glyph)
    membership = {g.index: i for i, group in enumerate(groups) for g in group}
    revised = False
    for line in _get_lines([g for g in glyphs if g.upright], chars, settings):
        for word in line._groups:
            owners = {membership.get(g.index, -1) for g in word}
            if len(owners) < 2 or -1 in owners:
                continue
            ordered = sorted(word, key=lambda g: g.index)
            if any(not 0 < b.index - a.index <= 6 or any(chars[a.index+1:b.index])
                   for a, b in zip(ordered, ordered[1:])):
                continue
            cx = (min(g.x0 for g in word) + max(g.x1 for g in word)) / 2
            cy = plain_sum(g.cy for g in word) / len(word)
            owner = [i for i, b in enumerate(containers) if b.x0 <= cx < b.x1 and b.y0 <= cy < b.y1]
            if len(owner) == 1:
                membership.update((g.index, owner[0]) for g in word)
                revised = True
    if revised:
        groups = [[] for _ in panels]
        for glyph in glyphs:
            if glyph.index in membership:
                groups[membership[glyph.index]].append(glyph)
    if any(len(g) < 25 or anchor.index not in {c.index for c in g}
           for g, (_, anchor, _) in zip(groups, panels)):
        return None
    paragraphs, lines = [], []
    from ._native_panel_zones import splitter
    from .tables import ruling_edges, merge_edges
    horizontal, _, too_complex = ruling_edges(page)
    zone_work = {}
    if _work is not None:
        _work['zones'] = zone_work
    partition = splitter(glyphs, chars, horizontal=merge_edges(horizontal)
                         if not too_complex and len(horizontal) <= 2000 else (), _work=zone_work)

    def add(group, side_first=False):
        ids = {g.index for g in group}
        local_curves = [p for p in curves if all(g.index in ids for line in p.lines for word in line._groups for g in word)]
        curved_ids = {g.index for p in local_curves for line in p.lines for word in line._groups for g in word}
        upright = [g for g in group if g.upright and g.index not in curved_ids]
        current = _get_lines(upright, chars, settings)
        side = _side_paragraphs([g for g in group if not g.upright and g.index not in curved_ids], chars)
        if side_first:
            paragraphs.extend(side)
            lines.extend(line for p in side for line in p.lines)
        lines.extend(current)
        paragraphs.extend(paragraph_blocks(current, settings))
        paragraphs.extend(local_curves)
        lines.extend(line for p in local_curves for line in p.lines)
        for paragraph in (() if side_first else side):
            paragraphs.append(paragraph)
            lines.extend(paragraph.lines)

    add(above)
    for group, (_, anchor, body) in zip(groups, panels):
        # Separate the prominent panel heading from nearby smaller axis ticks.
        size = anchor.y1 - anchor.y0
        heading = [g for g in group if g.upright and anchor.index <= g.index < anchor.index + 512
                   and g.y1 - g.y0 >= size * .85
                   and anchor.cy - 1 <= g.cy <= anchor.cy + size * 2.2]
        if heading:
            first, last = min(g.index for g in heading), max(g.index for g in heading)
            heading = [g for g in group if first <= g.index <= last]
        chosen = {g.index for g in heading}
        add(heading)
        rest = [g for g in group if g.index not in chosen]
        zones = partition(rest, body) if partition is not None else None
        if zones is None:
            add(rest)
        else:
            for name, members in zones:
                add(members, side_first=name == 'left')
    add(remaining)
    assert sum(len(g) for g in groups) + len(above) + len(remaining) == len(glyphs)
    return tuple(lines), tuple(paragraphs)
