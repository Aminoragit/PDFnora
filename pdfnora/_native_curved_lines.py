# SPDX-License-Identifier: Apache-2.0
"""Preserve continuous source lines whose glyph baselines bend gradually."""
from __future__ import annotations

import re
from bisect import bisect_left
from operator import attrgetter, not_

from .paper_columnfix import Box, Paragraph, TextLine, _word_groups, char_source, median

_UPRIGHT = attrgetter('upright')


def find(glyphs, chars, *, limit=200000, _work=None):
    work = {} if _work is None else _work
    work.update(spent=0, limit=limit, recovered=0, limited=False)
    if not 6 <= len(glyphs) <= 20000 or len(chars) > 100000:
        return ()
    if sum(map(not_, map(_UPRIGHT, glyphs))) < 3:
        return ()
    cost = len(glyphs) + len(chars)
    if cost > limit:
        work['limited'] = True
        return ()
    work['spent'] = cost
    source = char_source(chars)
    # A line is kept only with three turned glyphs of its own. When the budget
    # cannot run out (a line costs at most three units per character), lines with
    # fewer turned glyphs in their span are passed over before any test.
    turned_at = (sorted(g.index for g in glyphs if not g.upright)
                 if cost + 3 * len(source) <= limit else None)
    index = None
    result = []
    for match in re.finditer(r'[^\r\n\0]+', source):
        if turned_at is not None and (bisect_left(turned_at, match.end())
                                      - bisect_left(turned_at, match.start()) < 3):
            continue
        text = match.group().strip()
        if not 6 <= len(text) <= 120 or sum(c.isalpha() for c in text) < 4:
            continue
        start = match.start() + len(match.group()) - len(match.group().lstrip())
        positions = [start + i for i, c in enumerate(text) if not c.isspace()]
        cost = len(positions) * 3
        if work['spent'] + cost > limit:
            work['limited'] = True
            return ()
        work['spent'] += cost
        if index is None:
            index = {g.index: g for g in glyphs}
        group = [index.get(i) for i in positions]
        if any(g is None or g.char != source[i] for g, i in zip(group, positions)):
            continue
        turned = sum(not g.upright for g in group)
        if turned < 3 or turned == len(group):
            continue
        size = median([g.y1 - g.y0 for g in group])
        if size <= 0:
            continue
        box = Box(min(g.x0 for g in group), min(g.y0 for g in group),
                  max(g.x1 for g in group), max(g.y1 for g in group))
        drift = group[-1].cy - group[0].cy
        if box.width < box.height * 2 or not size * .5 <= abs(drift) <= box.width * .5:
            continue
        direction = 1 if drift > 0 else -1
        coherent = True
        for a, b in zip(group, group[1:]):
            dx = (b.x0 + b.x1 - a.x0 - a.x1) / 2
            dy = (b.cy - a.cy) * direction
            if not (0 < dx <= size * 3 and -size * .05 <= dy <= size * .6
                    and dy <= dx * .8 + size * .05):
                coherent = False
                break
        if not coherent:
            continue
        groups = tuple(tuple(g) for g in _word_groups(group, chars))
        text = ' '.join(''.join(g.char for g in word) for word in groups)
        line = TextLine(text, box, groups)
        result.append(Paragraph(text, box, (line,)))
        if len(result) > 32:
            work['limited'] = True
            return ()
    work['recovered'] = len(result)
    return tuple(result)
