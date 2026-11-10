# SPDX-License-Identifier: Apache-2.0
"""Preserve native code only with fixed glyph pitch and statement evidence."""

from __future__ import annotations

from dataclasses import replace
import math
import re

from .paper_columnfix import Paragraph, median, union_box

_STATEMENT = re.compile(r"^(?:#|(?:def|for|while|if|elif|else|return)\b|[A-Za-z_][\w.\[\], ]*\s*=)")
_CONTROL = re.compile(r"^(?:def|for|while|if|elif|else)\b.*:")
MAX_CODE_GLYPHS = 10000


def paragraph_markdown(block):
    if not getattr(block, "preformatted", False):
        level = getattr(block, "native_list_level", None)
        if level in (0, 1) and block.text.startswith("• "):
            return "    " * level + "- " + block.text[2:]
        return block.text
    fence = "`" * max(3, 1 + max((len(m[0]) for m in re.finditer(r"`+", block.text)), default=0))
    return fence + "\n" + block.text + "\n" + fence


def _fixed_lines(block, work):
    if not any(_STATEMENT.match(line.text.lstrip()) for line in block.lines):
        return None
    rows, widths = [], []
    for line in block.lines:
        if not all(
            math.isfinite(v)
            for v in (line.bbox.x0, line.bbox.y0, line.bbox.x1, line.bbox.y1, line.y)
        ):
            return None
        glyphs = []
        for group in line._groups:
            for glyph in group:
                work[0] += 1
                if work[0] > MAX_CODE_GLYPHS:
                    return None
                glyphs.append(glyph)
        if not glyphs:
            return None
        if any(not g.upright or len(g.char) != 1 or not g.char.isprintable() for g in glyphs):
            return None
        row_widths = [g.x1 - g.x0 for g in glyphs]
        if any(not math.isfinite(w) or w <= 0 for w in row_widths):
            return None
        widths.extend(row_widths)
        rows.append((line, sorted(glyphs, key=lambda g: g.x0)))
    if not widths:
        return None
    pitch = median(widths)
    # Loose boxes can include a wide glyph's overhang (not its advance).
    # Require a dominant pitch plus a small bound on every overhang; the grid
    # origin check below independently verifies actual character placement.
    if sum(abs(w - pitch) <= pitch * 0.03 for w in widths) < len(widths) * 0.85 or any(
        abs(w - pitch) > pitch * 0.12 for w in widths
    ):
        return None
    return rows, pitch


def _formatted(members, rows, pitch):
    if len(rows) < 3 or not any(_CONTROL.match(line.text.lstrip()) for line, _ in rows):
        return None
    if sum(bool(_STATEMENT.match(line.text.lstrip())) for line, _ in rows) < 3:
        return None
    rows = sorted(rows, key=lambda row: row[0].y)
    origin = min(g.x0 for _, glyphs in rows for g in glyphs)
    ysteps = [b[0].y - a[0].y for a, b in zip(rows, rows[1:]) if b[0].y > a[0].y]
    if not ysteps or any(not math.isfinite(step) for step in ysteps):
        return None
    ypitch = median(ysteps)
    rendered = []
    seen = set()
    for index, (line, glyphs) in enumerate(rows):
        if index:
            gap = max(1, round((line.y - rows[index - 1][0].y) / ypitch))
            if gap > 3:
                return None
            rendered.extend([""] * (gap - 1))
        cells, end = [], 0
        for glyph in glyphs:
            position = (glyph.x0 - origin) / pitch
            if not math.isfinite(position):
                return None
            column = round(position)
            if column < end or column > 239 or abs(position - column) > 0.12 or glyph.index in seen:
                return None
            seen.add(glyph.index)
            cells.append(" " * (column - end) + glyph.char)
            end = column + 1
        rendered.append("".join(cells).rstrip())
    if max(len(row) - len(row.lstrip()) for row in rendered) > 64:
        return None
    block = Paragraph(
        "\n".join(rendered), union_box([b.bbox for b in members]), tuple(line for line, _ in rows)
    )
    block.__dict__["preformatted"] = True
    return block


def preserve(layout, memo=None):
    """Do not create text or repair characters; render verified glyphs on a grid."""
    memo = {} if memo is None else memo
    paths = memo.get("human_paths", {})
    output, pending, rows, pitch, work = [], [], [], None, [0]

    def flush():
        if not pending:
            return
        block = _formatted(pending, rows, pitch)
        if block is None:
            output.extend(pending)
            return
        output.append(block)
        for name in ("human_paths", "human_sources"):
            mapping = memo.get(name)
            if mapping is not None and id(pending[0]) in mapping:
                mapping[id(block)] = mapping[id(pending[0])]
        if "human_block_lines" in memo:
            memo["human_block_lines"][block.text, block.bbox] = block.lines

    for block in layout.paragraphs:
        fixed = _fixed_lines(block, work) if work[0] <= MAX_CODE_GLYPHS else None
        compatible = fixed is not None
        if compatible and pending:
            previous = pending[-1].bbox
            compatible = (
                abs(fixed[1] - pitch) <= pitch * 0.03
                and 0 <= block.bbox.y0 - previous.y1 <= max(12, pitch * 3)
                and min(previous.x1, block.bbox.x1) > max(previous.x0, block.bbox.x0)
                and paths.get(id(pending[0])) == paths.get(id(block))
            )
        if not compatible:
            flush()
            pending, rows, pitch = [], [], None
        if fixed is None:
            output.append(block)
        else:
            pending.append(block)
            rows.extend(fixed[0])
            pitch = fixed[1]
    flush()
    formatted = any(getattr(block, "preformatted", False) for block in output)
    extra = ("native_code_layout_preserved",) if formatted else ()
    if work[0] > MAX_CODE_GLYPHS:
        extra += ("native_code_layout_limit_exceeded",)
    if not extra:
        return layout
    return replace(
        layout,
        paragraphs=tuple(output),
        markdown="\n\n".join(paragraph_markdown(block) for block in output),
        warnings=tuple(dict.fromkeys((*layout.warnings, *extra))),
    )
