# SPDX-License-Identifier: Apache-2.0
"""Native comparison tables bounded by repeated paired vertical-rule segments."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
import re

from .paper_columnfix import Settings, _get_lines, median
from .tables import TooComplex, _cluster


def cell_groups(vertical, glyphs, raw, taken, size, budget):
    """Repeated native segment endpoints and populated short text are joint evidence.

    Physical dividers define columns. Repeated paired segment extents define
    rows. Outer bounds enclose observed text, without inventing category cuts.
    """
    if not 8 <= len(vertical) <= 2000 or not 1 <= len(glyphs) <= 20000:
        return []

    def spend(cost):
        budget[0] -= cost
        if budget[0] < 0:
            raise TooComplex

    spend(len(vertical))
    edges = [edge for edge in vertical if 8 <= edge[2] - edge[1] <= 180]
    bands = []
    for tops in _cluster(edges, lambda e: e[1], 2):
        for group in _cluster(tops, lambda e: e[2], 2):
            xs = [median([e[0] for e in column]) for column in _cluster(group, lambda e: e[0], 2)]
            if 2 <= len(xs) <= 8 and all(b - a >= 16 for a, b in zip(xs, xs[1:])):
                bands.append(
                    (tuple(xs), median([e[1] for e in group]), median([e[2] for e in group]))
                )
    families = []
    for band in bands:
        spend(len(families) * 8)
        family = next(
            (
                f
                for f in families
                if len(f[0][0]) == len(band[0])
                and all(abs(a - b) <= 2 for a, b in zip(f[0][0], band[0]))
            ),
            None,
        )
        if family is None:
            if len(families) >= 32:
                return []
            families.append([band])
        else:
            family.append(band)
    families = [family for family in families if 4 <= len(family) <= 64]
    if not families:
        return []  # Ordinary charts/forms do not need a glyph sort for this stage.
    spend(len(glyphs))
    ordered = sorted((g for g in glyphs if g.index not in taken), key=lambda g: g.cy)
    centers = [g.cy for g in ordered]
    result = []
    for family in families:
        family = sorted(family, key=lambda b: b[1])
        heights = [bottom - top for _xs, top, bottom in family]
        typical = median(heights)
        if family[-1][2] - family[0][1] > size[1] * 0.65 or any(
            top < previous or top - previous > max(24, typical)
            for (_x, _t, previous), (_y, top, _b) in zip(family, family[1:])
        ):
            continue
        cuts = [median([band[0][i] for band in family]) for i in range(len(family[0][0]))]
        rows = []
        for _xs, top, bottom in family:
            first, last = bisect_left(centers, top), bisect_right(centers, bottom)
            spend(last - first)
            members = ordered[first:last]
            if any(not g.upright or g.y0 < top - 1 or g.y1 > bottom + 1 for g in members):
                break
            lines = _get_lines(members, raw, Settings(), maximum_gap=8)
            columns = [[] for _ in range(len(cuts) + 1)]
            for line in lines:
                spend(len(cuts))
                if (
                    len(line.text) > 60
                    or len(line.text.split()) > 4
                    or len(line.text) >= 14
                    and line.text.endswith((".", "!", "?", "。", "！", "？"))
                    or any(line.bbox.x0 < x - 1 and line.bbox.x1 > x + 1 for x in cuts)
                ):
                    break
                column = bisect_right(cuts, (line.bbox.x0 + line.bbox.x1) / 2)
                columns[column].append(line)
            else:
                if (
                    all(columns)
                    and sum(
                        any(re.search("[^\\W\\d_]", line.text) for line in column)
                        for column in columns
                    )
                    >= 2
                ):
                    rows.append((top, bottom, columns))
                    continue
            break
        if len(rows) != len(family):
            continue
        left = min(line.bbox.x0 for _t, _b, columns in rows for line in columns[0]) - 1
        right = max(line.bbox.x1 for _t, _b, columns in rows for line in columns[-1]) + 1
        unit = median([b - a for a, b in zip(cuts, cuts[1:])])
        if not (
            0 <= left < cuts[0] - 8
            and cuts[-1] + 8 < right <= size[0]
            and cuts[0] - left <= unit * 2
            and right - cuts[-1] <= unit * 2
        ):
            continue
        bounds = [left, *cuts, right]
        result.append(
            [(a, top, b, bottom) for top, bottom, _cols in rows for a, b in zip(bounds, bounds[1:])]
        )
    return result
