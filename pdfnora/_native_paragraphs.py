# SPDX-License-Identifier: Apache-2.0
"""Preserve explicit aligned native list/label boundaries and small date footers."""

from dataclasses import replace
import math
import re

from .paper_columnfix import Paragraph, median, union_box

MAX_LINES = 512
MAX_GLYPHS = 20000
_LABEL = re.compile(r"^[A-Z][A-Za-z]*(?: [A-Za-z]+){0,2}:\s+\S")
_DATE = re.compile(r"\d{1,4}([/.-])\d{1,2}\1\d{1,4}\Z")
_DATE_END = re.compile(r"\d{1,4}[/.-]\d{1,2}[/.-]\d{1,4}\s*\Z")
_KOREAN_CONNECTOR = re.compile(r"[가-힣][·⋅] [가-힣]")


def _connector_boundary(previous, following, chars):
    left, right = _glyphs(previous), _glyphs(following)
    if len(left) < 2 or not right:
        return False
    base, mark, next_glyph = left[-2], left[-1], right[0]
    if not (
        base.upright
        and mark.upright
        and next_glyph.upright
        and "가" <= base.char <= "힣"
        and mark.char in "·⋅"
        and "가" <= next_glyph.char <= "힣"
        and previous.text.endswith(base.char + mark.char)
        and following.text.startswith(next_glyph.char)
    ):
        return False
    a, b = mark.index, next_glyph.index
    if not (
        base.index + 1 == a
        and 0 <= base.index < a < b < len(chars)
        and b - a <= 3
        and chars[base.index] == base.char
        and chars[a] == mark.char
        and chars[b] == next_glyph.char
        and (b == a + 1 or all(c in "\r\n" for c in chars[a + 1 : b]))
    ):
        return False
    first_height, second_height = base.y1 - base.y0, next_glyph.y1 - next_glyph.y0
    return (
        all(
            math.isfinite(v)
            for g in (base, mark, next_glyph)
            for v in (g.x0, g.y0, g.x1, g.y1)
        )
        and first_height > 0
        and 0.6 <= second_height / first_height <= 1.7
        and next_glyph.x0 < base.x0
        and 0 < next_glyph.cy - base.cy <= max(first_height, second_height) * 2.5
    )


def _join_korean_connectors(layout, chars, memo):
    selected = [
        b
        for b in layout.paragraphs
        if len(b.lines) > 1
        and _KOREAN_CONNECTOR.search(b.text)
        and not getattr(b, "preformatted", False)
        and not getattr(b, "math_structured", False)
    ]
    if not selected:
        return layout
    glyph_count = sum(
        len(group)
        for block in selected
        for line in block.lines
        for group in line._groups
    )
    if glyph_count > MAX_GLYPHS or sum(len(b.lines) for b in selected) > MAX_LINES:
        return replace(
            layout,
            warnings=tuple(
                dict.fromkeys(
                    (*layout.warnings, "native_korean_connector_limit_exceeded")
                )
            ),
        )
    changed = {}
    joins = 0
    for block in selected:
        if not all(line._groups for line in block.lines):
            continue
        cursor = 0
        parts = []
        local = 0
        for index, line in enumerate(block.lines):
            if not block.text.startswith(line.text, cursor):
                break
            parts.append(line.text)
            cursor += len(line.text)
            if index + 1 < len(block.lines):
                following = block.lines[index + 1]
                if block.text.startswith(following.text, cursor):
                    pass
                elif block.text.startswith(" " + following.text, cursor):
                    if _connector_boundary(line, following, chars):
                        local += 1
                    else:
                        parts.append(" ")
                    cursor += 1
                else:
                    break
        else:
            if cursor == len(block.text) and local:
                rebuilt = replace(block, text="".join(parts))
                changed[id(block)] = rebuilt
                joins += local
                if memo is not None:
                    for name in ("human_paths", "human_sources"):
                        mapping = memo.get(name)
                        if mapping is not None and id(block) in mapping:
                            mapping[id(rebuilt)] = mapping[id(block)]
                    if "human_block_lines" in memo:
                        memo["human_block_lines"][rebuilt.text, rebuilt.bbox] = (
                            rebuilt.lines
                        )
    if not changed:
        return layout
    blocks = tuple(changed.get(id(b), b) for b in layout.paragraphs)
    if memo is not None:
        memo["native_korean_connector_work"] = dict(
            joins=joins, blocks=len(changed), glyphs=glyph_count
        )
    from ._native_code import paragraph_markdown

    return replace(
        layout,
        paragraphs=blocks,
        markdown="\n\n".join(paragraph_markdown(b) for b in blocks),
        warnings=tuple(
            dict.fromkeys((*layout.warnings, "native_korean_connector_joined"))
        ),
    )


def _glyphs(line):
    return [g for group in line._groups for g in group]


def _size(line):
    heights = [g.y1 - g.y0 for g in _glyphs(line) if g.upright]
    return (
        median(heights)
        if heights and all(math.isfinite(h) and h > 0 for h in heights)
        else 0
    )


def _marker(line):
    text = line.text.lstrip()
    kind = (
        "bullet" if text.startswith("• ") else "label" if _LABEL.match(text) else None
    )
    if kind is None:
        return None
    glyphs = _glyphs(line)
    if not glyphs or not all(g.upright for g in glyphs):
        return None
    if kind == "bullet" and glyphs[0].char == "•":
        return "bullet", glyphs[0].x0
    if kind == "label" and glyphs[0].char == text[0]:
        return "label", glyphs[0].x0
    return None


def _nested_bullets(block):
    """Admit two repeated indents with verified hanging continuation lines."""
    rows = []
    for index, line in enumerate(block.lines):
        marker = _marker(line)
        if marker and marker[0] == "bullet":
            glyphs = _glyphs(line)
            if len(glyphs) < 2:
                return {}
            rows.append((index, marker[1], _size(line), glyphs[1].x0))
        elif "•" in line.text:
            return {}
    if len(rows) < 4 or rows[0][0] != 0:
        return {}
    size = median([row[2] for row in rows])
    if size <= 0 or not all(
        math.isfinite(v) for row in rows for v in row[1:]
    ):
        return {}
    clusters = []
    for row in sorted(rows, key=lambda row: row[1]):
        if not clusters or row[1] - clusters[-1][0][1] > size * 0.4:
            clusters.append([])
        clusters[-1].append(row)
    if len(clusters) != 2 or any(len(group) < 2 for group in clusters):
        return {}
    indent = median([r[1] for r in clusters[1]]) - median(
        [r[1] for r in clusters[0]]
    )
    if not size * 0.8 <= indent <= size * 3:
        return {}
    levels = {row[0]: level for level, group in enumerate(clusters) for row in group}
    if levels[0] != 0:
        return {}
    bodies = {row[0]: row[3] for row in rows}
    for group in clusters:
        if max(r[3] for r in group) - min(r[3] for r in group) > size * 0.4:
            return {}
    prior_y, body_x = None, None
    for index, line in enumerate(block.lines):
        glyphs = _glyphs(line)
        if (
            not glyphs
            or any(not g.upright for g in glyphs)
            or not all(math.isfinite(v) for v in (
                line.bbox.x0, line.bbox.y0, line.bbox.x1, line.bbox.y1
            ))
            or line.bbox.width <= 0
            or not 0.8 * size <= _size(line) <= 1.25 * size
            or prior_y is not None and line.y <= prior_y
        ):
            return {}
        if index in levels:
            body_x = bodies[index]
            if not size * 0.4 <= body_x - glyphs[0].x0 <= size * 2:
                return {}
        elif abs(line.bbox.x0 - body_x) > size * 0.4:
            return {}
        prior_y = line.y
    return levels


def _cuts(block, dimensions):
    markers = {"bullet": [], "label": []}
    for index, line in enumerate(block.lines):
        marker = _marker(line)
        if marker:
            markers[marker[0]].append((index, marker[1], _size(line)))
    cuts, counts = {0}, dict(bullet=0, label=0, footer=0)
    for kind, rows in markers.items():
        if len(rows) < 2:
            continue
        size = median([row[2] for row in rows])
        if (
            size > 0
            and max(row[1] for row in rows) - min(row[1] for row in rows) <= size * 0.4
            and all(0.8 * size <= row[2] <= 1.25 * size for row in rows)
        ):
            cuts.update(row[0] for row in rows)
            counts[kind] = len(rows)
    width, height = dimensions
    last, previous = block.lines[-1], block.lines[-2]
    size, prior_size = _size(last), _size(previous)
    if (
        width > 0
        and height > 0
        and math.isfinite(width + height)
        and _DATE.fullmatch(last.text.strip())
        and size > 0
        and last.bbox.y0 >= height * 0.9
        and last.bbox.x1 <= width * 0.35
        and prior_size > size * 1.05
        and previous.bbox.width >= last.bbox.width * 3
        and 0 <= last.bbox.y0 - previous.bbox.y1 <= prior_size * 0.8
        and abs(last.bbox.x0 - previous.bbox.x0) <= prior_size
    ):
        cuts.add(len(block.lines) - 1)
        counts["footer"] = 1
    return sorted(cuts), counts


def _joined(lines, chars):
    text, wraps = lines[0].text, 0
    for previous, line in zip(lines, lines[1:]):
        joined = text.endswith("-") and line.text[:1].islower()
        if (
            text.endswith("-")
            and line.text[:1].isupper()
            and re.search(r"[A-Za-z]{2,}-$", text)
        ):
            left, right = _glyphs(previous), _glyphs(line)
            if (
                left
                and right
                and left[-1].char == "-"
                and right[0].char == line.text[0]
            ):
                a, b = left[-1].index, right[0].index
                gap = chars[a + 1 : b]
                if 1 <= b - a <= 3 and (
                    b == a + 1 or gap and all(c in "\r\n" for c in gap)
                ):
                    joined = True
                    wraps += 1
        text += ("" if joined else " ") + line.text
    return text, wraps


def repair(layout, dimensions, *, chars=(), memo=None):
    layout = _join_korean_connectors(layout, chars, memo)
    if not any(
        "•" in b.text or ":" in b.text or _DATE_END.search(b.text)
        for b in layout.paragraphs
    ):
        return layout
    selected = [
        b
        for b in layout.paragraphs
        if len(b.lines) > 1
        and not getattr(b, "preformatted", False)
        and not getattr(b, "math_structured", False)
        and ("•" in b.text or ":" in b.text or _DATE_END.search(b.text))
    ]
    if not selected:
        return layout
    count = sum(
        len(group) for b in selected for line in b.lines for group in line._groups
    )
    if count > MAX_GLYPHS or sum(len(b.lines) for b in selected) > MAX_LINES:
        return replace(
            layout,
            warnings=tuple(
                dict.fromkeys(
                    (*layout.warnings, "native_paragraph_structure_limit_exceeded")
                )
            ),
        )
    work = dict(
        split_blocks=0,
        bullet_starts=0,
        label_starts=0,
        date_footers=0,
        source_wrap_joins=0,
        nested_bullet_items=0,
        glyphs=count,
        paragraphs_before=len(layout.paragraphs),
    )
    replacements = {}
    for block in selected:
        if not all(line._groups for line in block.lines):
            continue  # OCR-only lines have no verified native glyph ownership.
        levels = _nested_bullets(block)
        if levels:
            cuts = sorted(levels)
            counts = dict(bullet=len(levels), label=0, footer=0)
        else:
            cuts, counts = _cuts(block, dimensions)
        if len(cuts) == 1:
            continue
        output = []
        for start, end in zip(cuts, [*cuts[1:], len(block.lines)]):
            lines = block.lines[start:end]
            text, wraps = _joined(lines, chars)
            paragraph = Paragraph(text, union_box([line.bbox for line in lines]), lines)
            if start in levels:
                object.__setattr__(paragraph, "native_list_level", levels[start])
            output.append(paragraph)
            work["source_wrap_joins"] += wraps
            if memo is not None:
                for name in ("human_paths", "human_sources"):
                    mapping = memo.get(name)
                    if mapping is not None and id(block) in mapping:
                        mapping[id(paragraph)] = mapping[id(block)]
                if "human_block_lines" in memo:
                    memo["human_block_lines"][paragraph.text, paragraph.bbox] = lines
        replacements[id(block)] = tuple(output)
        work["split_blocks"] += 1
        work["bullet_starts"] += counts["bullet"]
        work["label_starts"] += counts["label"]
        work["date_footers"] += counts["footer"]
        work["nested_bullet_items"] += len(levels)
    if not replacements:
        return layout
    blocks = tuple(p for b in layout.paragraphs for p in replacements.get(id(b), (b,)))
    work["paragraphs_after"] = len(blocks)
    if memo is not None:
        memo["native_paragraph_work"] = work
    from ._native_code import paragraph_markdown

    return replace(
        layout,
        paragraphs=blocks,
        markdown="\n\n".join(paragraph_markdown(p) for p in blocks),
        warnings=tuple(
            dict.fromkeys((*layout.warnings, "native_paragraph_boundaries_restored"))
        ),
    )
