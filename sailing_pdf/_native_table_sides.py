# SPDX-License-Identifier: Apache-2.0
"""Native compact row labels distinguish open table sides from chart grids."""
from __future__ import annotations

from bisect import bisect_right
import math

from .paper_columnfix import Settings, _get_lines, median


def support(prepared):
    if prepared is None or not 1 <= len(prepared[0]) <= 20000:
        return None
    glyphs, raw = prepared
    cache, settings, whole_words = {}, Settings(), None

    def check(group, run, interior, budget):
        nonlocal whole_words
        from .tables import _cluster, INTERSECT
        if len(group) > 2000 or budget < len(group) + len(run):
            return False, budget
        budget -= len(group) + len(run)
        ys = set(run)
        long = [edge for edge in group if edge[0] in ys and edge[2] - edge[1] >= 80]
        for left_group in _cluster(long, lambda e: e[1], INTERSECT):
            for band in _cluster(left_group, lambda e: e[2], INTERSECT):
                positions = sorted({edge[0] for edge in band})
                if len(positions) < 5:
                    continue
                top, bottom = positions[0], positions[-1]
                typical = median([b - a for a, b in zip(positions, positions[1:])])
                left, right = median([e[1] for e in band]), median([e[2] for e in band])
                if budget < len(interior):
                    return False, budget
                budget -= len(interior)
                cuts = sorted({x for x, vt, vb in interior if left + INTERSECT < x < right - INTERSECT
                               and vt <= top + INTERSECT and vb >= bottom - INTERSECT})
                key = left, top, right, bottom, tuple(cuts)
                if key in cache:
                    if cache[key]:
                        return True, budget
                    continue
                if len(cuts) < 2 or cuts[-1] - cuts[0] < 8:
                    cache[key] = False
                    continue
                if whole_words is None:
                    if budget < len(glyphs) * 2:
                        return False, budget
                    budget -= len(glyphs) * 2
                    whole_words = [word for line in _get_lines(glyphs, raw, settings, maximum_gap=12)
                                   for word in line.words]
                accepted = False
                for x0, x1 in ((left, cuts[0]), (cuts[-1], right)):
                    if not 8 <= x1 - x0 <= min(80, typical * 5):
                        continue
                    if budget < len(whole_words):
                        return False, budget
                    budget -= len(whole_words)
                    if any(sum(c.isalpha() for c in word.text) >= 2
                           and top <= word.bbox.center_y < bottom
                           and any(word.bbox.x0 + .1 < x < word.bbox.x1 - .1 for x in (x0, x1))
                           for word in whole_words):
                        continue  # Cropping a chart title can manufacture short row fragments.
                    if budget < len(glyphs):
                        return False, budget
                    budget -= len(glyphs)
                    members = [g for g in glyphs if x0 <= (g.x0 + g.x1) / 2 < x1 and top <= g.cy < bottom]
                    if not members:
                        continue
                    lines = _get_lines(members, raw, settings, maximum_gap=12)
                    occupied = set()
                    for line in lines:
                        letters = sum(c.isalpha() for c in line.text)
                        if (letters < 2 or letters <= sum(c.isdigit() for c in line.text)
                                or len(line.text) > 60 or len(line.text.split()) > 4
                                or line.bbox.height > typical * 1.8
                                or line.bbox.x0 - x0 > max(4, typical * .5)):
                            continue
                        row = bisect_right(positions, line.y) - 1
                        if 0 <= row < len(positions) - 1:
                            occupied.add(row)
                    if len(occupied) >= max(5, math.ceil((len(positions) - 1) * .6)):
                        accepted = True
                        break
                cache[key] = accepted
                if accepted:
                    return True, budget
        return False, budget

    return check
