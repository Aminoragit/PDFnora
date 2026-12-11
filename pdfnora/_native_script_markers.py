# SPDX-License-Identifier: Apache-2.0
"""Restore sub- and superscripts detached from lines set larger than the body text.

The line builder groups glyphs into rows with a tolerance taken from the page's
median glyph height and capped at 4.5 pt (``paper_columnfix._text_rows``, mirrored
in the native core). Ordinary scripts sit about a third of their base's height
off its centre, so on type larger than the body, or large enough for the cap, a
script becomes a line of its own. The paragraph builder then puts it before or
after its base line, or in a neighbouring paragraph: author marks, affiliation
numbers, footnote marks and formula subscripts lose their word.

Body-size lines keep such scripts in their row, where they read plainly
(``Caron1,2``, ``NO2``). This pass gives the detached scripts of larger lines that
same text. A script is attached only with all of this evidence: it is one short
mark or alphanumeric run; it touches the end of a glyph (or, raised, the start of
a word) of a larger line; its height and offset are those of a script of that
line's type size; and in the source it follows that glyph, or precedes that word,
with only spaces, line breaks or the host line's own glyphs in between. Anything
ambiguous keeps the previous result.
"""

from __future__ import annotations

from dataclasses import replace
import re

from ._native_inline_scripts import _joined
from .paper_columnfix import Paragraph, TextLine, median, union_box

MAX_GLYPHS = 50000
MAX_WORD_GLYPHS = 64
MAX_SCRIPT_GLYPHS = 8
SOURCE_REACH = 6  # source positions between a base glyph and its script
PREFIX_REACH = 3  # between a raised mark and the first glyph of its word
LARGER = 1.1  # line row share against the page tolerance; see _large

_MARK = "[*\u2217\u2020\u2021\u00a7\u00b6]"  # * ∗ † ‡ § ¶
_ITEM = rf"(?:[0-9]{{1,3}}|[A-Za-z]|{_MARK}{{1,3}})"
# One letter (Greek included) or up to four digits, a comma list such as 1,2 or a,b,
# one to three marks, each optionally closed by ")" as in the 1) footnote style.
_SCRIPT = re.compile(
    rf"(?:[A-Za-z\u0370-\u03ff]|[0-9]{{1,4}}|{_ITEM}(?:,{_ITEM}){{1,3}}|{_MARK}{{1,3}})\)?"
)
_SPACES = frozenset(" \t\u00a0\r\n")


def _tolerance(size):
    # The row tolerance of paper_columnfix._text_rows for a typical glyph height.
    return max(0.1, min(1.8, size * 0.5), min(4.5, size * 0.38))


def _candidate(line):
    if len(line._groups) != 1 or line._word_texts:
        return False
    group = line._groups[0]
    if not group or len(group) > MAX_SCRIPT_GLYPHS or not _SCRIPT.fullmatch(line.text):
        return False
    if "".join(g.char for g in group) != line.text or any(not g.upright for g in group):
        return False
    return all(b.index == a.index + 1 for a, b in zip(group, group[1:]))


def _metrics(line, cache):
    # Type size and centre of a line: medians, so that marks and tall symbols
    # barely move them.
    found = cache.get(id(line))
    if found is None:
        glyphs = [g for group in line._groups for g in group]
        found = cache[id(line)] = (
            median([g.y1 - g.y0 for g in glyphs]),
            median([g.cy for g in glyphs]),
        )
    return found


def _offset(script, size, centre):
    box = script.bbox
    if size <= 0 or not 0.3 * size <= box.y1 - box.y0 <= 0.8 * size:
        return None
    dy = box.center_y - centre
    if not 0.15 * size <= abs(dy) <= 0.45 * size:
        return None
    return dy


def _suffix_gap(host, gi, position, script, size):
    """Gap from a glyph's right edge to a script that starts there and stays clear
    of the next glyph; None otherwise."""
    groups, box = host._groups, script.bbox
    base = groups[gi][position]
    if not base.x1 - 0.15 * size <= box.x0 <= base.x1 + 0.3 * size:
        return None
    if position + 1 < len(groups[gi]):
        following = groups[gi][position + 1]
    elif gi + 1 < len(groups):
        following = groups[gi + 1][0]
    else:
        following = None
    if following is not None and following.x0 < box.x1 - 0.15 * size:
        return None
    return max(0.0, box.x0 - base.x1)


def _prefix_gap(host, gi, script, size):
    """Gap from a raised mark to the first glyph of the word after it; None when
    the mark does not sit in the space before that word."""
    groups, box = host._groups, script.bbox
    gap = groups[gi][0].x0 - box.x1
    if not -0.15 * size <= gap <= 0.6 * size:
        return None
    if gi and groups[gi - 1][-1].x1 > box.x0 + 0.15 * size:
        return None
    return max(0.0, gap)


def _spaced(chars, start, end):
    return any(0 <= k < len(chars) and chars[k] in _SPACES for k in range(start, end))


def _options(line, where, chars, qualified):
    """At most one suffix and one prefix placement of the script ``line``."""
    group = line._groups[0]
    first, last = group[0], group[-1]
    options = []
    between = None
    for k in range(first.index - 1, first.index - 1 - SOURCE_REACH, -1):
        entry = where.get(k)
        if entry is None:
            if 0 <= k < len(chars) and chars[k] in _SPACES:
                continue
            break
        host, gi, position = entry
        if host is line or (between is not None and host is not between):
            break
        found = qualified(host)
        if found is None:
            break
        size, centre = found
        dy = _offset(line, size, centre)
        gap = None
        if dy is not None and host._groups[gi][position].upright:
            gap = _suffix_gap(host, gi, position, line, size)
        if gap is not None:
            separate = gap >= max(1.5, 0.25 * size) and _spaced(chars, k + 1, first.index)
            options.append((gap, size, "suffix", host, gi, position, separate))
            break
        # Glyphs of one line may stand between a base and its script in the
        # source (an accent placed after its word), glyphs of another may not.
        between = host
    for k in range(last.index + 1, last.index + 1 + PREFIX_REACH):
        entry = where.get(k)
        if entry is None:
            if 0 <= k < len(chars) and chars[k] in _SPACES:
                continue
            break
        host, gi, position = entry
        found = None if host is line or position else qualified(host)
        if found is not None and host._groups[gi][0].upright:
            size, centre = found
            dy = _offset(line, size, centre)
            gap = None if dy is None or dy >= 0 else _prefix_gap(host, gi, line, size)
            if gap is not None:
                separate = gap >= max(1.5, 0.25 * size) and k > last.index + 1
                options.append((gap, size, "prefix", host, gi, 0, separate))
        break
    if len(options) == 2:
        # A mark between two words belongs to the one it touches.
        (gap_a, size_a, *_), (gap_b, size_b, *_) = options
        if abs(gap_a - gap_b) < 0.15 * max(size_a, size_b):
            return []
        options = [min(options, key=lambda option: option[0])]
    return options


def _rebuilt(host, placed):
    """``host`` with the script glyphs inserted, or None if a word grows too long."""
    after, before, extra_after, extra_before = {}, {}, {}, {}
    for kind, gi, position, separate, script in placed:
        glyphs = tuple(script._groups[0])
        if kind == "suffix":
            if separate and position + 1 == len(host._groups[gi]):
                extra_after[gi] = glyphs
            else:
                after[(gi, position)] = glyphs
        elif separate:
            extra_before[gi] = glyphs
        else:
            before[gi] = glyphs
    groups = []
    for gi, group in enumerate(host._groups):
        if gi in extra_before:
            groups.append(extra_before[gi])
        merged = list(before.get(gi, ()))
        for position, glyph in enumerate(group):
            merged.append(glyph)
            merged.extend(after.get((gi, position), ()))
        if len(merged) > MAX_WORD_GLYPHS:
            return None
        groups.append(tuple(merged))
        if gi in extra_after:
            groups.append(extra_after[gi])
    texts = ["".join(g.char for g in group) for group in groups]
    return TextLine(
        " ".join(texts),
        union_box([host.bbox, *(item[4].bbox for item in placed)]),
        tuple(groups),
    )


def attach(layout, chars=()):
    """``(layout, joined source indices, limited)``.

    The layout is the same object when no script is attached. Glyph objects, their
    indices and coordinates are kept; only lines and paragraphs are rebuilt.
    """
    candidates = [line for line in layout.lines if _candidate(line)]
    if not candidates:
        return layout, (), False
    if sum(len(group) for line in layout.lines for group in line._groups) > MAX_GLYPHS:
        return layout, (), True
    heights = [g.y1 - g.y0 for line in layout.lines for group in line._groups for g in group]
    body = [h for h in heights if h >= 2] or [h for h in heights if h > 0]
    limit = LARGER * _tolerance(median(body) if body else 9.0)
    wanted = set()
    for line in candidates:
        group = line._groups[0]
        wanted.update(range(group[0].index - SOURCE_REACH, group[0].index))
        wanted.update(range(group[-1].index + 1, group[-1].index + 1 + PREFIX_REACH))
    where, repeated = {}, set()
    for line in layout.lines:
        for gi, group in enumerate(line._groups):
            for position, glyph in enumerate(group):
                if glyph.index in wanted:
                    if glyph.index in where:
                        repeated.add(glyph.index)
                    where[glyph.index] = (line, gi, position)
    for index in repeated:
        del where[index]
    cache = {}

    def qualified(host):
        # A plain line whose own row share, 0.38 of its type size, exceeds the
        # page's row tolerance: its ordinary scripts fall outside that tolerance.
        if host._word_texts or not host._groups:
            return None
        size, centre = _metrics(host, cache)
        return (size, centre) if 0.38 * size >= limit else None

    chosen = {}
    for line in candidates:
        options = _options(line, where, chars, qualified)
        if len(options) == 1:
            _, size, _, host, _, _, _ = options[0]
            centre = _metrics(host, cache)[1]
            # A raised/lowered pair is mathematical structure, not a plain
            # author marker or chemical suffix. Source-local lookup is bounded.
            neighbours = {
                id(entry[0]): entry[0]
                for index in range(line._groups[0][0].index - MAX_SCRIPT_GLYPHS,
                                   line._groups[0][-1].index + MAX_SCRIPT_GLYPHS + 1)
                if (entry := where.get(index)) is not None
            }
            if any(other is not line and _candidate(other)
                   and abs(other.bbox.x0 - line.bbox.x0) <= 0.3 * size
                   and (other.bbox.center_y - centre) * (line.bbox.center_y - centre) < 0
                   and _offset(other, size, centre) is not None
                   for other in neighbours.values()):
                continue
            chosen[id(line)] = (line, options[0])
    # A script is not a host, and one glyph or word takes one script per side.
    slots = {}
    for key, (line, (_gap, _size, kind, host, gi, position, _separate)) in chosen.items():
        slots.setdefault((id(host), kind, gi, position), []).append(key)
    for key, (line, option) in list(chosen.items()):
        host, kind, gi, position = option[3], option[2], option[4], option[5]
        if id(host) in chosen or len(slots[(id(host), kind, gi, position)]) > 1:
            del chosen[key]
    if not chosen:
        return layout, (), False
    placements = {}
    for line, (_gap, _size, kind, host, gi, position, separate) in chosen.values():
        placements.setdefault(id(host), (host, []))[1].append(
            (kind, gi, position, separate, line)
        )
    changed, removed, joined = {}, {}, []
    for key, (host, placed) in placements.items():
        rebuilt = _rebuilt(host, placed)
        if rebuilt is None:
            continue
        changed[key] = rebuilt
        for item in placed:
            removed[id(item[4])] = key
            joined.extend(g.index for g in item[4]._groups[0])
    if not changed:
        return layout, (), False
    owner = {id(line): pi for pi, block in enumerate(layout.paragraphs) for line in block.lines}
    blocks = []
    for pi, block in enumerate(layout.paragraphs):
        lines = tuple(
            changed.get(id(line), line) for line in block.lines if id(line) not in removed
        )
        if len(lines) == len(block.lines) and all(a is b for a, b in zip(lines, block.lines)):
            blocks.append(block)
            continue
        if not lines:
            continue
        donated = any(
            id(line) in removed and owner.get(removed[id(line)]) != pi for line in block.lines
        )
        if donated:
            bbox = union_box([line.bbox for line in lines])
        else:
            bbox = union_box([block.bbox, *(line.bbox for line in lines)])
        blocks.append(Paragraph(_joined(lines), bbox, lines))
    lines = tuple(
        changed.get(id(line), line) for line in layout.lines if id(line) not in removed
    )
    restored = replace(
        layout,
        paragraphs=tuple(blocks),
        lines=lines,
        markdown="\n\n".join(block.text for block in blocks),
    )
    return restored, tuple(sorted(joined)), False
