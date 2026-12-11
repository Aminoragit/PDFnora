# SPDX-License-Identifier: Apache-2.0
"""Present verified native overlay pairs without deleting source glyphs."""

from __future__ import annotations

from dataclasses import replace
import math

from .paper_columnfix import Paragraph, TextLine
from ._native_inline_scripts import _joined

MAX_PAIRS = 32
MAX_SCAN_GLYPHS = 50000


def aligned(slash, base):
    if not slash.upright or not base.upright:
        return False
    if not all(
        math.isfinite(v) for g in (slash, base) for v in (g.x0, g.y0, g.x1, g.y1)
    ):
        return False
    sw, sh = slash.x1 - slash.x0, slash.y1 - slash.y0
    bw, bh = base.x1 - base.x0, base.y1 - base.y0
    if min(sw, sh, bw, bh) <= 0 or not 0.85 <= sh / bh <= 1.2:
        return False
    overlap_x = min(slash.x1, base.x1) - max(slash.x0, base.x0)
    overlap_y = min(slash.y1, base.y1) - max(slash.y0, base.y0)
    return (
        overlap_x >= min(sw, bw) * 0.8
        and overlap_y >= min(sh, bh) * 0.8
        and abs((slash.x0 + slash.x1 - base.x0 - base.x1) / 2) <= bh * 0.25
        and abs(slash.cy - base.cy) <= bh * 0.2
    )


def repair(layout, pairs=(), memo=None):
    if not pairs:
        return layout
    work = dict(scanned_glyphs=0, applied=(), limited=False)
    if memo is not None:
        memo["native_math_overlay_work"] = work

    def diagnostic(name):
        return replace(layout, warnings=tuple(dict.fromkeys((*layout.warnings, name))))

    if len(pairs) > MAX_PAIRS:
        work["limited"] = True
        return diagnostic("native_math_overlay_limit_exceeded")
    target = set()
    for first, second, value in pairs:
        if (
            not isinstance(first, int)
            or not isinstance(second, int)
            or min(first, second) < 0
            or abs(first - second) != 1
            or value != "≠"
            or first in target
            or second in target
        ):
            return diagnostic("native_math_overlay_unapplied")
        target.update((first, second))
    positions, owners, eligible = {}, {}, set()
    for block in layout.paragraphs:
        if (
            not getattr(block, "preformatted", False)
            and _joined(block.lines) == block.text
        ):
            eligible.add(id(block))
        for line in block.lines:
            owners.setdefault(id(line), []).append(id(block))
    for line in layout.lines:
        for gi, group in enumerate(line._groups):
            for position, glyph in enumerate(group):
                work["scanned_glyphs"] += 1
                if work["scanned_glyphs"] > MAX_SCAN_GLYPHS:
                    work["limited"] = True
                    return diagnostic("native_math_overlay_limit_exceeded")
                if glyph.index in target:
                    positions.setdefault(glyph.index, []).append(
                        (line, gi, position, glyph)
                    )
    edits = {}
    for first, second, value in pairs:
        a, b = positions.get(first, ()), positions.get(second, ())
        if len(a) != 1 or len(b) != 1:
            continue
        line, gi, pi, slash = a[0]
        other, gj, pj, base = b[0]
        ownership = owners.get(id(line), ())
        if (
            line is not other
            or gi != gj
            or abs(pi - pj) != 1
            or slash.char != "6"
            or base.char != "="
            or not aligned(slash, base)
            or len(ownership) != 1
            or ownership[0] not in eligible
        ):
            continue
        edits.setdefault(id(line), {}).setdefault(gi, []).append(
            (pi, pj, value, (first, second, value))
        )
    changed, applied = {}, []
    for line in layout.lines:
        selected = edits.get(id(line))
        if not selected or (
            line._word_texts and len(line._word_texts) != len(line._groups)
        ):
            continue
        texts = (
            list(line._word_texts)
            if line._word_texts
            else ["".join(g.char for g in group) for group in line._groups]
        )
        for gi, local in selected.items():
            group = line._groups[gi]
            raw_text = "".join(g.char for g in group)
            substitutions, skip = {}, set()
            for pi, pj, value, _ in local:
                substitutions[min(pi, pj)] = value
                skip.add(max(pi, pj))
            canonical = "".join(
                substitutions.get(i, g.char)
                for i, g in enumerate(group)
                if i not in skip
            )
            current = texts[gi]
            if current == raw_text or current == canonical:
                texts[gi] = canonical
            elif len(local) == 1:
                pi, pj, value, _ = local[0]
                token = "".join(group[i].char for i in sorted((pi, pj)))
                if raw_text.count(token) == current.count(token) == 1:
                    texts[gi] = current.replace(token, value, 1)
                elif (
                    current.count(value) == raw_text.count(value) + 1
                    and token not in current
                ):
                    pass  # Already composed with inline-script presentation.
                else:
                    continue
            else:
                continue
            applied.extend(item[3] for item in local)
        text = " ".join(texts)
        if text != line.text:
            changed[id(line)] = TextLine(text, line.bbox, line._groups, tuple(texts))
    work["applied"] = tuple(sorted(set(applied)))
    warnings = list(layout.warnings)
    if applied:
        warnings.append("native_math_overlay_restored")
    if len(set(applied)) != len(pairs):
        warnings.append("native_math_overlay_unapplied")
    if not changed:
        revised_warnings = tuple(dict.fromkeys(warnings))
        return (
            layout
            if revised_warnings == layout.warnings
            else replace(layout, warnings=revised_warnings)
        )
    blocks = []
    for block in layout.paragraphs:
        lines = tuple(changed.get(id(line), line) for line in block.lines)
        blocks.append(
            Paragraph(_joined(lines), block.bbox, lines)
            if lines != block.lines
            else block
        )
    return replace(
        layout,
        paragraphs=tuple(blocks),
        lines=tuple(changed.get(id(line), line) for line in layout.lines),
        markdown="\n\n".join(block.text for block in blocks),
        warnings=tuple(dict.fromkeys(warnings)),
    )
