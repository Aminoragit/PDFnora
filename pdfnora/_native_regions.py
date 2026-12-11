# SPDX-License-Identifier: Apache-2.0
"""Vertical whitespace channels and evidence-gated region cuts for native pages.

A channel is a vertical strip that no glyph enters over a run of consecutive text
rows. Gutters between columns are channels; so are the gaps between a table's
label and value columns, which is why a channel only proposes a cut: the cut is
made over line boxes and only where the two sides carry evidence that they are
read one after the other (see the ``*_evidence`` functions). Without such evidence
every caller keeps its previous result.
"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from operator import attrgetter
import re

from .paper_columnfix import TextLine, median

# Glyph visits while tracking channels; a page beyond the budget proposes none.
MAX_CHANNEL_WORK = 600_000
# Recursion depth of the region cut, as in _reading_order.spatial_blocks.
MAX_CUT_DEPTH = 32
# Lines in one region cut; larger pages keep their previous order.
MAX_CUT_LINES = 4_000
_NUMBER = re.compile(r'^[+\-\u2212]?[0-9]+(?:\.[0-9]+)?$')
_Y0, _Y1 = attrgetter('y0'), attrgetter('y1')
_LETTER = re.compile(r'[A-Za-z\u00c0-\u024f\u0370-\u052f\u3041-\u30ff\u3400-\u9fff\uac00-\ud7a3]')


def _features(line, cache):
    """``(tick, numeric, heading, prose)`` text tests of a line, each made once.

    ``cache`` (a dict, or None) lives for one region cut; it keeps the line too, so
    its id cannot be reused by another line meanwhile. The tests read only the text.
    """
    entry = cache.get(id(line)) if cache is not None else None
    if entry is not None and entry[0] is line:
        return entry[1]
    text = line.text
    letters = len(_LETTER.findall(text))
    found = (_NUMBER.fullmatch(text.strip()) is not None,
             len(text) <= 32 and any('0' <= c <= '9' for c in text) and letters <= 6,
             (sum('A' <= c <= 'Z' or 'a' <= c <= 'z' for c in text) >= 8
              or sum('\uac00' <= c <= '\ud7a3' for c in text) >= 4),
             len(text.split()) >= 4 and letters >= 15)
    if cache is not None:
        cache[id(line)] = (line, found)
    return found


def has_numeric_axis(side, *, cache=None):
    """Four evenly spaced values on one vertical numeric axis, not score cells."""
    ticks = ([l for l in side if _features(l, cache)[0]] if cache is not None
             else [l for l in side if _NUMBER.fullmatch(l.text.strip())])
    if len(ticks) < 4:
        return False
    # Numeric boxes on an axis share a right edge. Work is bounded per region.
    ticks.sort(key=lambda l: l.bbox.x1)
    groups = []
    for line in ticks:
        if not groups or line.bbox.x1 - groups[-1][0].bbox.x1 > max(1, .2 * line.bbox.height):
            groups.append([])
        groups[-1].append(line)
    for group in groups:
        ordered = sorted(group, key=lambda l: l.y)
        for i in range(len(ordered) - 3):
            run = ordered[i:i + 4]
            values = [float(l.text.strip().replace('\u2212', '-')) for l in run]
            steps = [b - a for a, b in zip(values, values[1:])]
            ys = [b.y - a.y for a, b in zip(run, run[1:])]
            slopes = [s / y for s, y in zip(steps, ys)] if all(y > 0 for y in ys) else []
            if (slopes and slopes[0] and min(ys) > .5 * max(l.bbox.height for l in run)
                    and all(abs(s - slopes[0]) <= abs(slopes[0]) * .1 for s in slopes)):
                return True
    return False


def _row_spans(row, lo: float, hi: float):
    """Merged x intervals of the row's glyphs whose centre lies in [lo, hi), and the
    row's typical glyph height."""
    spans: list[list[float]] = []
    heights = []
    last = None  # spans[-1]
    for glyph in row:
        x0, x1 = glyph.x0, glyph.x1
        if not lo <= (x0 + x1) / 2 < hi:
            continue
        height = glyph.y1 - glyph.y0
        if height >= 2:
            heights.append(height)
        if last is not None and x0 <= last[1]:
            if x1 > last[1]:
                last[1] = x1
        else:
            last = [x0, x1]
            spans.append(last)
    return spans, (median(heights) if heights else 9.0)


def channels(rows, lo: float = float("-inf"), hi: float = float("inf"), *,
             line_gap_factor: float = 4.7, minimum_rows: int = 6,
             work: dict | None = None) -> list[tuple]:
    """Channels ``(x0, x1, top, bottom, open_rows, support, merged)`` among ``rows``.

    ``rows`` are :func:`paper_columnfix._text_rows` rows (top to bottom, each left to
    right); only glyphs centred in ``[lo, hi)`` count. A channel starts at a gap of at
    least ``max(6, 0.9 em)`` between two glyphs of one row and continues down while
    each following row leaves a strip of at least ``max(4, 0.6 em)`` of it free (the
    strip narrows to what stays free). ``open_rows`` counts the rows it passes,
    ``support`` those with text on both sides, ``merged`` whether one of those rows
    spans the channel with a gap that ``_get_lines`` keeps inside one line (at most
    ``max(20, line_gap_factor x median glyph width)``). Rows without glyphs in the
    range neither block nor count. Returns channels passing ``minimum_rows`` rows
    with support from at least two rows; none once the work budget is spent.
    """
    work = {} if work is None else work
    spent = work.get("spent", 0)
    active: list[list] = []  # [x0, x1, top, bottom, open_rows, support, merged, keep]
    found: list[tuple] = []

    def close(channel):
        if channel[4] >= minimum_rows and channel[5] >= 2:
            found.append(tuple(channel[:7]))

    for row in rows:
        spent += len(row)
        if spent > MAX_CHANNEL_WORK:
            work.update(spent=spent, limited=True)
            return []
        spans, em = _row_spans(row, lo, hi)
        if not spans:
            continue
        top = min(map(_Y0, row))
        bottom = max(map(_Y1, row))
        split_gap = None
        continued: list[list] = []
        for channel in active:
            spent += len(spans)
            if spent > MAX_CHANNEL_WORK:
                work.update(spent=spent, limited=True)
                return []
            left, right = channel[0], channel[1]
            # The widest strip of [left, right] that this row leaves free.
            best, cursor = (0.0, left, left), left
            for x0, x1 in spans:
                if x1 <= cursor:
                    continue
                if x0 >= right:
                    break
                if x0 > cursor and x0 - cursor > best[0]:
                    best = (x0 - cursor, cursor, x0)
                cursor = max(cursor, x1)
                if cursor >= right:
                    break
            if cursor < right and right - cursor > best[0]:
                best = (right - cursor, cursor, right)
            width, a, b = best
            if width < channel[7]:
                close(channel)
                continue
            both = spans[0][0] < a and spans[-1][1] > b
            merged = channel[6]
            if both and not merged:
                if split_gap is None:
                    split_gap = max(20.0, line_gap_factor * median([g.x1 - g.x0 for g in row]))
                before = max(x1 for x0, x1 in spans if x1 <= a)
                after = min(x0 for x0, x1 in spans if x0 >= b)
                merged = after - before <= split_gap
            continued.append([a, b, channel[2], bottom, channel[4] + 1,
                              channel[5] + int(both), merged, channel[7]])
        for (_x0, a), (b, _x1) in zip(spans, spans[1:]):
            if b - a < max(6.0, 0.9 * em):
                continue
            spent += len(continued)
            if spent > MAX_CHANNEL_WORK:
                work.update(spent=spent, limited=True)
                return []
            if any(c[0] < b and a < c[1] for c in continued):
                continue  # inside a running channel
            if split_gap is None:
                split_gap = max(20.0, line_gap_factor * median([g.x1 - g.x0 for g in row]))
            continued.append([a, b, top, bottom, 1, 1, b - a <= split_gap, max(4.0, 0.6 * em)])
        active = continued
    for channel in active:
        close(channel)
    work.update(spent=spent)
    return found


def split_positions(found) -> tuple[list[float], float]:
    """``_get_lines`` column splits, and their gutter gap, for the channels that some
    row would otherwise bridge within one line.

    ``_get_lines`` cuts a row at split ``s`` across a gap of at least the gutter gap
    whose left glyph ends by ``s + 10`` and whose right glyph starts at ``s + 4`` or
    later; ``min(centre, x1 - 4)`` satisfies both for every row of the channel.
    """
    positions, narrowest = [], None
    for x0, x1, _top, _bottom, _rows, _support, merged in found:
        if not merged:
            continue
        positions.append(min((x0 + x1) / 2, x1 - 4.0))
        narrowest = x1 - x0 if narrowest is None else min(narrowest, x1 - x0)
    if not positions:
        return [], 15.0
    return sorted(set(positions)), min(15.0, max(4.0, 0.8 * narrowest))


def reline(lines, found, chars, settings):
    """Split only lines inside a channel's vertical extent; never alter caches."""
    from .paper_columnfix import _get_lines
    merged = [channel for channel in found if channel[6]]
    if len(lines) * len(merged) > MAX_CHANNEL_WORK:
        return lines
    output = []
    for line in lines:
        local = [channel for channel in merged if channel[2] <= line.y <= channel[3]
                 and line.bbox.x0 < channel[0] < channel[1] < line.bbox.x1]
        positions, gap = split_positions(local)
        if not positions:
            output.append(line)
            continue
        glyphs = sorted((g for group in line._groups for g in group), key=lambda g: (g.x0, g.index))
        parts = _get_lines(glyphs, chars, settings, rows=[glyphs], memo={},
                           column_splits=positions, gutter_gap=gap)
        output.extend(parts if len(parts) > 1 else [line])
    return output


def _gap(lines: list, start: str, end: str):
    """Widest gap of the lines' projection on one axis: ``(gap, before, after)``."""
    ordered = sorted(lines, key=lambda line: getattr(line.bbox, start))
    reach = getattr(ordered[0].bbox, end)
    best, position = 0.0, 0
    for i, line in enumerate(ordered[1:], 1):
        distance = getattr(line.bbox, start) - reach
        if distance > best:
            best, position = distance, i
        reach = max(reach, getattr(line.bbox, end))
    return best, ordered[:position], ordered[position:]


def _xcuts(lines, minimum):
    ordered = sorted(lines, key=lambda line: line.bbox.x0)
    reach, gaps = ordered[0].bbox.x1, []
    for index, line in enumerate(ordered[1:], 1):
        gap = line.bbox.x0 - reach
        if gap >= minimum:
            gaps.append((gap, index))
        reach = max(reach, line.bbox.x1)
    # The widest gap may isolate a legend; try other supported gutters too.
    for gap, index in sorted(gaps, reverse=True)[:16]:
        yield gap, ordered[:index], ordered[index:]


def cut(lines, accept, *, headings=False, heading_share=.68, guides=(),
        possible=None) -> list[list[TextLine]] | None:
    """Line groups in reading order, or None when no vertical cut is accepted.

    A region is cut at the widest vertical whitespace gap of its line boxes when
    ``accept(left, right)`` holds (left side first), otherwise at its widest
    horizontal gap (upper side first). Regions with no accepted vertical cut below
    them stay one group, so paragraph assembly sees the same lines as before.

    ``possible(region)`` False promises that ``accept`` holds for no split of the
    region or of any part of it (too few qualifying lines, say). Such a region is
    not searched; its result is the one a search would give. Its work is bounded
    from above, and a page whose bound could reach the budget is searched in full,
    so the budget decision stays exact too.
    """
    lines = list(lines)
    if len(lines) < 2 or len(lines) > MAX_CUT_LINES:
        return None

    spent = bound = 0
    # One visit spends at most this per line of its region; the regions of one
    # recursion level are disjoint, and a region of n lines has n - 1 levels at most.
    per_visit = 16 + len(guides[:64])

    # The heading and whitespace splits can both reach one sub-region: a finished
    # search is reused with the work it spent, so the budget counts it each time.
    searched = {}

    def visit(region, depth):
        nonlocal spent, bound
        if len(region) < 2 or depth >= MAX_CUT_DEPTH:
            return [region], False
        key = (depth, *map(id, region))  # every line lives as long as ``lines``
        found = searched.get(key)
        if found is not None:
            groups, accepted, used, bounded = found
            spent += used
            bound += bounded
            return [list(group) for group in groups], accepted
        start, start_bound = spent, bound
        groups, accepted = search(region, depth)
        if spent <= MAX_CHANNEL_WORK:
            searched[key] = (groups, accepted, spent - start, bound - start_bound)
        return groups, accepted

    def search(region, depth):
        nonlocal spent, bound
        if possible is not None and not possible(region):
            bound += len(region) * per_visit * min(MAX_CUT_DEPTH - depth, len(region) - 1)
            return [region], False
        height = median([max(1.0, line.bbox.height) for line in region])
        selected = None
        for xgap, left, right in _xcuts(region, max(4.0, (.4 if headings else .6) * height)):
            spent += len(region)
            if spent > MAX_CHANNEL_WORK:
                return [region], False
            if accept(left, right, xgap):
                selected = left, right
                break
        if selected is not None:
            left, right = selected
            trailing = []
            if headings:
                # An unpaired text note below BOTH numeric panels belongs to
                # their band, even when its box is short and left aligned.
                for side, other in ((left, right), (right, left)):
                    edge = max(l.bbox.y1 for l in other)
                    notes = [l for l in side if l.bbox.y0 > edge
                             and len(_LETTER.findall(l.text)) >= 8
                             and not any('0' <= c <= '9' for c in l.text)]
                    if len(notes) == 1:
                        trailing.extend(notes)
                left = [l for l in left if all(l is not n for n in trailing)]
                right = [l for l in right if all(l is not n for n in trailing)]
            return (visit(left, depth + 1)[0] + visit(right, depth + 1)[0]
                    + ([trailing] if trailing else [])), True
        for channel in guides[:64]:
            spent += len(region)
            if spent > MAX_CHANNEL_WORK:
                return [region], False
            above = [l for l in region if l.y < channel[2]]
            body = [l for l in region if channel[2] <= l.y <= channel[3]]
            below = [l for l in region if l.y > channel[3]]
            if not body or not (above or below):
                continue
            left = [l for l in body if l.bbox.x1 <= channel[0] + .01]
            right = [l for l in body if l.bbox.x0 >= channel[1] - .01]
            if (left and right and len(left) + len(right) == len(body)
                    and accept(left, right, channel[1] - channel[0])):
                ordered = []
                for part in (above, left, right, below):
                    if part:
                        ordered.extend(visit(part, depth + 1)[0])
                return ordered, True
        if headings:
            x0, x1 = min(l.bbox.x0 for l in region), max(l.bbox.x1 for l in region)
            top = min(l.bbox.y0 for l in region)
            wide = [l for l in region if l.bbox.width >= heading_share * (x1 - x0)
                    and l.bbox.y0 <= top + height]
            if wide:
                header = min(wide, key=lambda l: l.y)
                above = [l for l in region if l is not header and l.y < header.y]
                below = [l for l in region if l is not header and l.y >= header.y]
                a, ca = visit(above, depth + 1) if above else ([], False)
                b, cb = visit(below, depth + 1) if below else ([], False)
                if ca or cb:
                    return a + [[header]] + b, True
        ygap, above, below = _gap(region, "y0", "y1")
        if ygap >= max(3.0, 0.65 * height) and above and below:
            upper, cut_above = visit(above, depth + 1)
            lower, cut_below = visit(below, depth + 1)
            if cut_above or cut_below:
                return upper + lower, True
        return [region], False

    groups, accepted = visit(lines, 0)
    if bound and spent + bound > MAX_CHANNEL_WORK:
        return cut(lines, accept, headings=headings, heading_share=heading_share, guides=guides)
    return groups if accepted and spent <= MAX_CHANNEL_WORK else None


def panel_possible(region, cache):
    """Whether ``panel_evidence`` can accept a split of ``region`` or of a part of it.

    Both sides must be a panel (at least four tick values) or prose (at least three
    long lines); a tick is never long, so two disjoint sides need these lines.
    """
    return _qualifying(region, cache, 2)


def _qualifying(lines, cache, sides):
    """Whether ``lines`` hold ``sides`` (1 or 2) disjoint groups of four ticks or
    three long lines, counted until the answer is known."""
    ticks = long = 0
    for line in lines:
        tick, _numeric, _heading, prose = _features(line, cache)
        if tick:
            ticks += 1
        elif prose:
            long += 1
        else:
            continue
        if ticks // 4 + long // 3 >= sides:
            return True
    return False


def column_possible(region, settings, page_width, cache):
    """Whether ``column_evidence`` can accept a split of ``region`` or of a part of it:
    one side must hold ``minimum_column_lines`` body lines."""
    count = 0
    for line in region:
        entry = cache.get(id(line))
        if entry is None or entry[0] is not line:
            entry = (line, len(line.text.strip()) >= settings.minimum_line_characters
                     and line.bbox.width >= page_width * settings.minimum_line_width_ratio
                     and _prose(line))
            cache[id(line)] = entry
        count += entry[1]
        if count >= settings.minimum_column_lines:
            return True
    return False


def panel_evidence(left, right, gap, *, cache=None):
    """Independent numeric panels, each with its own substantial heading.

    A label/value table fails because its label side has no numeric axis. A
    numeric matrix fails because short headers such as Year/Value are not panel
    titles. Ambiguous arrangements keep the previous reading order. ``cache``
    (see ``_features``) shares the per-line text tests across the cuts of a region.
    """
    def panel(side):
        if len(side) < 5:
            return False
        numeric = [l for l in side if _features(l, cache)[1]]
        if len(numeric) < 3 or not has_numeric_axis(side, cache=cache):
            return False
        top = min(l.y for l in side)
        bottom = max(l.y for l in side)
        return any(l.y <= top + .45 * (bottom - top) and _features(l, cache)[2] for l in side)
    def prose(side):
        long = [l for l in side if _features(l, cache)[3]]
        return len(long) >= 3 and len(long) * 2 >= len(side)

    # Each side needs four ticks (a panel) or three long lines (prose); counting
    # them is cheaper than either test. Both tests are pure: a left side that is
    # neither a panel nor prose decides the result before the right side is examined.
    if not (_qualifying(left, cache, 1) and _qualifying(right, cache, 1)):
        return False
    a = panel(left)
    if not (a or prose(left)):
        return False
    b = panel(right)
    if a and b:
        return True
    if not (b or prose(right)):
        return False
    if a != b and gap >= 2.0 * median([l.bbox.height for l in left + right]):
        return True  # An explanatory paragraph beside an independently titled plot.
    # Aligned label/value cells belong to a single row-wise table.
    ordered = sorted(right, key=lambda l: l.y)
    ys = [l.y for l in ordered]
    paired = 0
    for line in left:
        tolerance = .25 * max(1.0, line.bbox.height)
        a, b = bisect_left(ys, line.y - tolerance), bisect_right(ys, line.y + tolerance)
        if b - a > 32:
            return False
        paired += any(_aligned(line, other) for other in ordered[a:b])
    return paired * 2 < min(len(left), len(right))


def _prose(line: TextLine) -> bool:
    text = line.text
    return len(text.split()) >= 5 or sum(ord(c) > 0x2FFF for c in text) >= 14


def _aligned(a: TextLine, b: TextLine) -> bool:
    """Same text row and similar type: a label beside the line it labels."""
    low, high = sorted((max(1.0, a.bbox.height), max(1.0, b.bbox.height)))
    return abs(a.y - b.y) <= 0.25 * low and high <= 1.6 * low


def column_evidence(left, right, settings, page_width: float, *, minimum_fraction=.5) -> bool:
    """Whether two sides of a gutter are columns read one after the other.

    Both sides are prose columns (at least ``minimum_column_lines`` lines of running
    text, half of the side, each side at least a quarter of the page wide), or one
    side is such a column and the other a sidebar whose lines do not sit on the
    column's text rows. Label columns, table cells, code comments and margin
    headings share text rows with what they belong to and are rejected.
    """
    def body(side):
        lines = [line for line in side
                 if len(line.text.strip()) >= settings.minimum_line_characters
                 and line.bbox.width >= page_width * settings.minimum_line_width_ratio
                 and _prose(line)]
        width = max(line.bbox.x1 for line in side) - min(line.bbox.x0 for line in side)
        column = (len(lines) >= settings.minimum_column_lines and len(lines) >= minimum_fraction * len(side)
                  and width >= 0.25 * page_width)
        return column, lines

    if any(max(l.bbox.y1 for l in side) - min(l.bbox.y0 for l in side)
           < 3 * median([l.bbox.height for l in side]) for side in (left, right)):
        return False  # A horizontal navigation/footer strip is not a column.
    left_column, left_body = body(left)
    right_column, right_body = body(right)
    if left_column and right_column:
        return True
    if left_column == right_column:
        return False
    sidebar, text = (right, left_body) if left_column else (left, right_body)
    text = sorted(text, key=lambda line: line.y)
    ys = [line.y for line in text]
    paired = 0
    for line in sidebar:
        tolerance = 0.25 * max(1.0, line.bbox.height)
        k = bisect_left(ys, line.y - tolerance)
        end = bisect_right(ys, line.y + tolerance)
        if end - k > 32:
            return False
        if any(_aligned(line, other) for other in text[k:end]):
            paired += 1
    return 3 * paired <= len(sidebar)


def regional_blocks(lines, found, settings):
    """A long supported gutter bounds a regional page's panel body.

    Headers and footers outside that gutter are emitted around the body. Sparse
    illustration labels may reduce the prose share, so established regional
    pages use a 30% share while retaining the minimum number of prose lines.
    """
    if not lines:
        return None
    height = max(l.bbox.y1 for l in lines) - min(l.bbox.y0 for l in lines)
    choices = [c for c in found if c[5] >= 10 and c[3] - c[2] >= .5 * height]
    if not choices:
        return None
    channel = max(choices, key=lambda c: c[3] - c[2])
    before, body, after = [], [], []
    for line in lines:
        (before if line.y < channel[2] else after if line.y > channel[3] else body).append(line)
    if not body:
        return None
    def accept(a, b, gap):
        local_width = max(l.bbox.x1 for l in a + b) - min(l.bbox.x0 for l in a + b)
        return column_evidence(a, b, settings, local_width, minimum_fraction=.3)

    guides = sorted(found, key=lambda c: c[3] - c[2], reverse=True)
    size = median([l.bbox.height for l in body])
    prominent = [l for l in body if l.bbox.height >= size * 1.45]
    left = [l for l in prominent if l.bbox.x1 <= channel[0]]
    right = sorted((l for l in prominent if l.bbox.x0 >= channel[1]), key=lambda l: l.y)
    right_ys = [l.y for l in right]
    starts = []
    for line in sorted(left, key=lambda l: l.y):
        i = bisect_left(right_ys, line.y - size * .35)
        if i < len(right) and right[i].y <= line.y + size * .35:
            edge = min(line.bbox.y0, right[i].bbox.y0) - size * .35
            if not starts or edge - starts[-1] >= 4 * size:
                starts.append(edge)
    # Repeated pairs of prominent titles establish rows of independent panels.
    # Complete a pair before advancing to the next pair below it.
    if len(starts) >= 2:
        bands = [[] for _ in range(len(starts) + 1)]
        for line in body:
            bands[bisect_right(starts, line.y)].append(line)
        groups = []
        for band in bands:
            if not band:
                continue
            left_band = [l for l in band if l.bbox.x1 <= channel[0]]
            right_band = [l for l in band if l.bbox.x0 >= channel[1]]
            if not left_band or not right_band or len(left_band) + len(right_band) != len(band):
                return None
            for panel in (left_band, right_band):
                groups.extend(cut(panel, accept, headings=True, heading_share=.6, guides=guides) or [panel])
    else:
        groups = cut(body, accept, headings=True, heading_share=.6, guides=guides)
        if groups is None:
            return None
    from .paper_columnfix import paragraph_blocks
    return [p for group in ([before] if before else []) + groups + ([after] if after else [])
            for p in paragraph_blocks(group, settings)]
