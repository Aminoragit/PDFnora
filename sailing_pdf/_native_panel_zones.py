# SPDX-License-Identifier: Apache-2.0
"""Separate local panel zones using an already verified native background."""
from __future__ import annotations

import re

from .paper_columnfix import Box, median, plain_sum


def splitter(glyphs, chars, *, horizontal=(), limit=200000, _work=None):
    work = {} if _work is None else _work
    work.update(spent=0, limit=limit, limited=False, split_panels=0)
    if not 1 <= len(glyphs) <= 20000 or len(chars) > 100000:
        return None
    cost = len(glyphs) + len(chars)
    if cost > limit:
        work['limited'] = True
        return None
    work['spent'] = cost
    source = ''.join(c if len(c) == 1 else '\ufffc' if c else '\0' for c in chars)
    known = {g.index for g in glyphs}
    if any(not 0 <= g.index < len(chars) or chars[g.index] != g.char for g in glyphs):
        return None
    atoms = {}
    # Keep source words atomic at geometric seams. Oversized/unknown source runs
    # retain per-glyph membership rather than allocating a large token object.
    for match in re.finditer(r'[^\s\0]+', source):
        if match.end() - match.start() <= 120:
            atoms.update((i, match.start()) for i in range(match.start(), match.end()) if i in known)
    if not known.issubset(atoms):
        return None

    def consume(cost):
        if work['spent'] + cost > limit:
            work['limited'] = True
            return False
        work['spent'] += cost
        return True

    def plot_box(body, words):
        if not horizontal or len(horizontal) > 2000:
            return body
        if not consume(len(horizontal) * 8 + len(words) * 2):
            return None
        from .tables import _cluster, INTERSECT
        edges = [e for e in horizontal if body.y0 <= e[0] <= body.y1
                 and body.x0 - 3 <= e[1] < e[2] <= body.x1 + 3
                 and e[2] - e[1] >= body.width * .6]
        numbers = []
        for word in words.values():
            text = ''.join(g.char for g in sorted(word, key=lambda g: g.index))
            if re.fullmatch(r'[−+-]?\d+(?:\.\d+)?', text):
                numbers.append((min(g.x0 for g in word), max(g.x1 for g in word),
                                plain_sum(g.cy for g in word) / len(word)))
        best = None
        for left in _cluster(edges, lambda e: e[1], INTERSECT):
            for band in _cluster(left, lambda e: e[2], INTERSECT):
                ys = sorted({round(e[0], 2) for e in band})
                if len(ys) < 3:
                    continue
                x0, x1 = median([e[1] for e in band]), median([e[2] for e in band])
                if not consume(len(numbers) * len(ys)):
                    return None
                ticks = [cy for a, b, cy in numbers if x0 - 24 <= b <= x0 + 2 and a < x0
                         and any(abs(cy - y) <= 2 for y in ys)]
                if len({round(y) for y in ticks}) >= 3 and (best is None or len(ticks) > best[0]):
                    best = len(ticks), x0, x1
        return Box(best[1], body.y0, best[2], body.y1) if best else body

    def partition(group, body):
        cost = len(group) * 3
        if not consume(cost):
            return None
        words = {}
        for g in group:
            words.setdefault(atoms.get(g.index, -g.index-1), []).append(g)
        body = plot_box(body, words)
        if body is None:
            return None
        zones = {name: [] for name in ('left', 'body', 'bottom', 'right')}
        left_numbers = 0
        for word in words.values():
            cx = (min(g.x0 for g in word) + max(g.x1 for g in word)) / 2
            cy = plain_sum(g.cy for g in word) / len(word)
            name = ('bottom' if cy >= body.y1 else 'left' if cx < body.x0
                    else 'right' if cx >= body.x1 else 'body')
            zones[name].extend(word)
            if name == 'left':
                text = ''.join(g.char for g in sorted(word, key=lambda g: g.index))
                left_numbers += bool(re.fullmatch(r'[−+-]?\d+(?:\.\d+)?', text))
        # A lone overflowing annotation is not an axis. Require repeated ticks
        # or a rotated unit label before separating the left strip.
        if left_numbers < 3 and sum(not g.upright for g in zones['left']) < 3:
            zones['body'].extend(zones['left'])
            zones['left'] = []
        if len(zones['right']) < 20:
            zones['body'].extend(zones['right'])
            zones['right'] = []
        if sum(bool(z) for z in zones.values()) < 2:
            return None
        work['split_panels'] += 1
        for members in zones.values():
            members.sort(key=lambda g: g.index)
        return tuple((name, zones[name]) for name in ('left', 'body', 'bottom', 'right') if zones[name])

    return partition
