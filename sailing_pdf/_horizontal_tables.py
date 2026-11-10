# SPDX-License-Identifier: Apache-2.0
"""Infer missing verticals only inside repeated horizontal table rules."""
from __future__ import annotations

from bisect import bisect_left, bisect_right
import re

from .paper_columnfix import Settings, Word, _get_lines, median
from .tables import TooComplex, _cluster, text_edges


def cell_groups(horizontal, glyphs, raw, taken, size, budget):
    """Rule endpoints, repeated text alignment and short cells are joint evidence.

    A chart's axis ticks and an underlined prose list do not meet these conditions.
    Work and candidate counts share the existing table assignment budget.
    """
    edges = [edge for edge in horizontal if edge[2] - edge[1] >= max(80, size[0] * .16)]
    if len(edges) < 4 or len(edges) > 2000:
        return []
    ordered = sorted((glyph for glyph in glyphs if glyph.index not in taken), key=lambda glyph: glyph.cy)
    centers = [glyph.cy for glyph in ordered]
    output = []
    for left_group in _cluster(edges, lambda edge: edge[1], 2):
        for group in _cluster(left_group, lambda edge: edge[2], 2):
            positions = sorted({edge[0] for edge in group})
            if len(positions) < 4:
                continue
            gaps = [b - a for a, b in zip(positions, positions[1:]) if b - a >= 4]
            if not gaps:
                continue
            typical = median(gaps)
            if not 6 <= typical <= 80:
                continue
            runs = [[]]
            for y in positions:
                if runs[-1] and y - runs[-1][-1] > typical * 2:
                    runs.append([])
                runs[-1].append(y)
            left, right = median([edge[1] for edge in group]), median([edge[2] for edge in group])
            for rows in runs:
                if not 4 <= len(rows) <= 256:
                    continue
                start, end = bisect_left(centers, rows[0]), bisect_right(centers, rows[-1])
                budget[0] -= end - start
                if budget[0] < 0:
                    raise TooComplex
                members = [glyph for glyph in ordered[start:end]
                           if left <= (glyph.x0 + glyph.x1) / 2 <= right]
                lines = _get_lines(members, raw, Settings(), maximum_gap=12)
                if len(lines) < (len(rows) - 1) * 2:
                    continue
                short = sum(len(line.text) <= 60 and len(line.text.split()) <= 4 for line in lines)
                if short < len(lines) * .85:
                    continue
                _horizontal, vertical = text_edges([Word(line.text, line.bbox) for line in lines])
                xs = sorted(edge[0] for edge in vertical[:-1])
                columns = []
                for x in xs:
                    if not columns or x - columns[-1][-1] > max(6, typical * .45):
                        columns.append([])
                    columns[-1].append(x)
                if not 3 <= len(columns) <= 12:
                    continue
                # Use visible left/right boundaries and aligned starts for interior
                # cuts. Tiny label indents stay in the same column.
                cuts = [left, *(min(column) - 1 for column in columns[1:]), right]
                if any(b - a < 8 for a, b in zip(cuts, cuts[1:])):
                    continue
                row_counts = [0] * (len(rows) - 1)
                occupied = [set() for _ in row_counts]
                for line in lines:
                    i = bisect_right(rows, line.y) - 1
                    j = bisect_right(cuts, (line.bbox.x0 + line.bbox.x1) / 2) - 1
                    if 0 <= i < len(row_counts) and 0 <= j < len(cuts) - 1:
                        row_counts[i] += 1
                        occupied[i].add(j)
                if sum(len(cols) >= 3 for cols in occupied) < max(3, len(occupied) * .6):
                    continue
                # A header immediately above the first rule is retained when it
                # has multiple independently positioned short text fragments.
                first = bisect_left(centers, rows[0] - typical)
                header = [glyph for glyph in ordered[first:start]
                          if left <= glyph.x0 and glyph.x1 <= right]
                header_lines = _get_lines(header, raw, Settings(), maximum_gap=12)
                if len(header_lines) >= 3 and all(len(line.text) <= 60 for line in header_lines):
                    aligned = True
                    for line in header_lines:
                        if not re.fullmatch(r'(?:19|20)\d{2}(?:년)?(?:\d\))?', line.text.replace(' ', '')):
                            continue
                        center = (line.bbox.x0 + line.bbox.x1) / 2
                        column = bisect_right(cuts, center) - 1
                        partners = [item for item in lines if
                                    bisect_right(cuts, (item.bbox.x0 + item.bbox.x1) / 2) - 1 == column]
                        # An empty year column beside repeated unit labels cannot
                        # inherit their cell. Leave merged/blank columns as prose
                        # until both the alignment and span can be established.
                        if (partners and 0 <= column < len(cuts) - 1
                                and abs(center - median([(item.bbox.x0 + item.bbox.x1) / 2 for item in partners]))
                                > max(typical * 2, (cuts[column + 1] - cuts[column]) * .3)):
                            aligned = False
                            break
                    if not aligned:
                        continue
                    rows = [min(line.bbox.y0 for line in header_lines) - 1, *rows]
                cells = [(a, top, b, bottom) for top, bottom in zip(rows, rows[1:]) for a, b in zip(cuts, cuts[1:])]
                output.append(cells)
                if len(output) >= 32:
                    return output
    return output
