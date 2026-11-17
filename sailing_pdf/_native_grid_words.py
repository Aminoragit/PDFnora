# SPDX-License-Identifier: Apache-2.0
"""Keep plot grids that repeatedly bisect native words out of table output."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
import re

from .tables import merge_edges


def rejector(
    prepared, lines, vertical, warnings, *, horizontal=(), limit=250000, _work=None
):
    """Bounded evidence from original strokes and whole native word ownership.

    One overflowing header is insufficient. At least four words, three separate
    text rows and two separated physical vertical rules must all cut logical
    cells. Vertical labels instead require four separate columns plus three
    aligned numeric ticks on a linear physical axis. Reuse exact cell owners.
    """
    work = {} if _work is None else _work
    work.update(limit=limit, spent=0, candidates=0, groups_checked=0, rejected=0)
    if prepared is None or not 0 < len(prepared[0]) <= 20000 or not vertical:
        return None
    if len(vertical) > 2000:
        return None
    rules = merge_edges(vertical)
    xs = [edge[0] for edge in rules]
    records, remaining = [], limit

    def exceeded():
        work['limited'] = True
        if "native_grid_word_limit_exceeded" not in warnings:
            warnings.append("native_grid_word_limit_exceeded")

    def consume(cost):
        nonlocal remaining
        if cost > remaining:
            exceeded()
            return False
        remaining -= cost
        work["spent"] += cost
        return True

    def collect(source_lines, edges, positions, rotated=False):
        for line in source_lines:
            for group in line._groups:
                if not consume(len(group)):
                    return None
                if sum(g.char.isalpha() for g in group) < 3:
                    continue
                left, right = min(g.x0 for g in group), max(g.x1 for g in group)
                top, bottom = min(g.y0 for g in group), max(g.y1 for g in group)
                height = bottom - top
                cuts = []
                for x, y0, y1 in edges[
                    bisect_right(positions, left + 0.5) : bisect_left(
                        positions, right - 0.5
                    )
                ]:
                    if not consume(len(group) + 1):
                        return None
                    if y0 > top + height * 0.2 or y1 < bottom - height * 0.2:
                        continue  # An extended logical side is not a painted stroke.
                    before = [g for g in group if (g.x0 + g.x1) / 2 < x]
                    after = [g for g in group if (g.x0 + g.x1) / 2 > x]
                    if before and after:
                        a = max(before, key=lambda g: g.x1)
                        b = min(after, key=lambda g: g.x0)
                        # Geometry may join adjacent cells whose unrelated source
                        # runs are far apart in the text array. Empty alias slots
                        # are allowed; real intervening characters are not.
                        if (
                            not 0 <= a.index < b.index < len(prepared[1])
                            or b.index - a.index > 6
                        ):
                            continue
                        if not consume(b.index - a.index - 1):
                            return None
                        if any(prepared[1][i] for i in range(a.index + 1, b.index)):
                            continue
                        cuts.append((x, a.index, b.index))
                if cuts:
                    records.append(
                        (
                            tuple(g.index for g in group),
                            line.y,
                            height,
                            tuple(cuts),
                            rotated,
                        )
                    )
                    work["candidates"] += 1
                    if len(records) > 256:
                        exceeded()
                        return None
        return True

    if not collect(lines, rules, xs):
        return None
    ticks, horizontal_rules = [], []
    if horizontal and len(horizontal) <= 2000 and len(prepared[1]) <= 100000:
        from .paper_columnfix import Box, Glyph, TextLine, _side_paragraphs

        if not consume(len(prepared[0])):
            return None
        turned = [g for g in prepared[0] if not g.upright]
        if turned:
            if not consume(len(prepared[1]) + len(turned) * 3):
                return None
            paragraphs = _side_paragraphs(turned, prepared[1])
            horizontal_rules = merge_edges(horizontal)
            # Rotate source-ordered vertical words into a temporary reading
            # frame. Public glyphs and owners always retain source coordinates.
            for sign in (-1, 1):
                rotated_lines = []
                for paragraph in paragraphs:
                    for line in paragraph.lines:
                        for group in line._groups:
                            if (
                                len(group) < 3
                                or (group[-1].cy - group[0].cy) * sign <= 0
                            ):
                                continue
                            shifted = tuple(
                                Glyph(
                                    g.index,
                                    g.char,
                                    min(sign * g.y0, sign * g.y1),
                                    g.x0,
                                    max(sign * g.y0, sign * g.y1),
                                    g.x1,
                                    True,
                                )
                                for g in group
                            )
                            box = Box(
                                min(g.x0 for g in shifted),
                                min(g.y0 for g in shifted),
                                max(g.x1 for g in shifted),
                                max(g.y1 for g in shifted),
                            )
                            if (box.width >= box.height * 2
                                    and max(g.cy for g in shifted) - min(g.cy for g in shifted) <= box.height * .35):
                                rotated_lines.append(
                                    TextLine(line.text, box, (shifted,))
                                )
                edges = sorted((sign * y, a, b) for y, a, b in horizontal_rules)
                if not collect(rotated_lines, edges, [e[0] for e in edges], True):
                    return None
            index = {g.index: g for g in prepared[0]}
            from .paper_columnfix import char_source
            source = char_source(prepared[1])
            for match in re.finditer(
                r"(?<![\w.])[−+-]?\d{1,6}(?:\.\d{1,4})?(?![\w.])", source
            ):
                group = [index.get(i) for i in range(match.start(), match.end())]
                if any(g is None or not g.upright for g in group):
                    continue
                ticks.append(
                    (
                        float(match.group().replace("−", "-")),
                        Box(
                            min(g.x0 for g in group),
                            min(g.y0 for g in group),
                            max(g.x1 for g in group),
                            max(g.y1 for g in group),
                        ),
                    )
                )
    if len(records) < 4:
        return None

    def rejected(owners):
        work["groups_checked"] += 1
        if not consume(len(owners)):
            return False
        cost = sum(len(group) for group in owners.values())
        if not consume(cost):
            return False
        ownership = {g.index: cell for cell, group in owners.items() for g in group}
        crossed, seams, rotated_crossed = [], set(), []
        for indices, y, height, cuts, rotated in records:
            if not consume(len(indices) + len(cuts)):
                return False
            if not all(index in ownership for index in indices):
                continue
            active = [x for x, a, b in cuts if ownership[a] != ownership[b]]
            if active:
                if rotated:
                    rotated_crossed.append((y, height))
                else:
                    crossed.append((y, height))
                    seams.update(active)
        if len(rotated_crossed) >= 4:
            columns = []
            for x, width in sorted(rotated_crossed):
                if not columns or x - columns[-1] > max(2, width * 0.6):
                    columns.append(x)
            if len(columns) >= 4 and _axis_ticks(
                owners, ticks, horizontal_rules, consume
            ):
                if "native_grid_crosses_vertical_labels" not in warnings:
                    warnings.append("native_grid_crosses_vertical_labels")
                work["rejected"] += 1
                return True
            if work.get('limited'):
                return False
        if len(crossed) < 4 or not seams or max(seams) - min(seams) < 8:
            return False
        rows = []
        for y, height in sorted(crossed):
            if not rows or y - rows[-1] > max(2, height * 0.6):
                rows.append(y)
        if len(rows) < 3:
            return False
        if "native_grid_crosses_words" not in warnings:
            warnings.append("native_grid_crosses_words")
        work["rejected"] += 1
        return True

    return rejected


def _axis_ticks(owners, ticks, rules, consume):
    """Three aligned external numeric ticks on a constant linear physical axis."""
    glyphs = [g for group in owners.values() for g in group]
    if not glyphs:
        return False
    left = min(cell[0] for cell in owners)
    top, bottom = min(g.y0 for g in glyphs), max(g.y1 for g in glyphs)
    right = max(g.x1 for g in glyphs)
    aligned = []
    for value, box in ticks:
        if not consume(1):
            return False
        if not (
            left - max(12, box.height * 4) <= box.x1 <= left + 2
            and box.x0 < left
            and top - box.height <= box.center_y <= bottom + box.height
        ):
            continue
        if not consume(len(rules)):
            return False
        if any(
            abs(y - box.center_y) <= max(1, box.height * 0.25)
            and a <= left + 3
            and b >= right - 3
            for y, a, b in rules
        ):
            aligned.append((box.center_y, value, box.x1))
    aligned.sort()
    for a, b, c in zip(aligned, aligned[1:], aligned[2:]):
        dy1, dy2, dv1, dv2 = b[0] - a[0], c[0] - b[0], b[1] - a[1], c[1] - b[1]
        if (
            min(dy1, dy2) >= 5
            and max(abs(a[2] - b[2]), abs(b[2] - c[2])) <= 2
            and dv1 * dv2 > 0
            and abs(dv1 - dv2) <= abs(dv1) * 0.02
            and abs(dy1 - dy2) <= max(1, dy1 * 0.05)
        ):
            return True
    return False
