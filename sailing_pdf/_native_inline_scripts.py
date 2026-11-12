# SPDX-License-Identifier: Apache-2.0
"""Attach source-adjacent small inline scripts within native prose paragraphs."""

from __future__ import annotations

from dataclasses import replace
import re

from .paper_columnfix import Paragraph, TextLine, median, union_box

MAX_CANDIDATES = 64
MAX_GLYPHS = 50000
MAX_WORD_GLYPHS = 64
_SCRIPT = re.compile(r"[A-Za-z0-9\u0370-\u03ff]{1,4}\Z")


def _joined(lines):
    parts = []
    previous = ""
    for line in lines:
        if parts and not (previous.endswith("-") and line.text[:1].islower()):
            parts.append(" ")
        parts.append(line.text)
        previous = line.text
    return "".join(parts)


def _relation(base, script):
    height, small = base.y1 - base.y0, script.y1 - script.y0
    if height <= 0 or not 0.3 * height <= small <= 0.8 * height:
        return None
    dy = script.cy - base.cy
    if not 0.15 * height <= abs(dy) <= 0.9 * height:
        return None
    if not base.x0 - height * 0.15 <= script.x0 <= base.x1 + height * 0.4:
        return None
    return "_" if dy > 0 else "^"


def _crlf(chars, before, after):
    return (
        0 <= before < after < len(chars)
        and after == before + 3
        and chars[before + 1] == "\r"
        and chars[before + 2] == "\n"
    )


def _plain_subscript(glyph, children):
    # A digit subscript of a capital letter is a chemical formula (CO2, CH4, N2O). Where
    # the line builder keeps such a subscript in its line, the formula reads plain, so a
    # restored one reads plain too: the text then does not depend on which layout stage
    # ran or whether it detached the subscript. Math scripts keep their markup.
    char = glyph.char
    return (
        len(char) == 1 and "A" <= char <= "Z" and not children["^"]
        and all(
            len(node[0].char) == 1 and "0" <= node[0].char <= "9"
            and not node[1]["_"] and not node[1]["^"]
            for node in children["_"]
        )
    )


def _formatted(group, inserted, chars=()):
    # A tiny source-ordered tree preserves nested g_{theta_s}, rather than
    # flattening a recovered exponent into an ordinary decimal digit.
    if any(b.index <= a.index for a, b in zip(group, group[1:])):
        return None
    roots, stack, attached = [], [], set()
    for glyph in group:
        node = [glyph, {"_": [], "^": []}]
        while stack:
            role = _relation(stack[-1][0], glyph)
            if role:
                stack[-1][1][role].append(node)
                attached.add(glyph.index)
                break
            stack.pop()
        else:
            roots.append(node)
        stack.append(node)
        if len(stack) > 4:
            return None
    if not inserted <= attached:
        return None

    def text(nodes):
        parts = []
        for glyph, children in nodes:
            parts.append(glyph.char)
            for role in ("_", "^"):
                if not children[role]:
                    continue
                if role == "_" and _plain_subscript(glyph, children):
                    parts.append(text(children[role]))
                else:
                    parts.extend((role, "{", text(children[role]), "}"))
        return "".join(parts)

    def glyphs(node):
        yield node[0]
        for role in ("_", "^"):
            for child in node[1][role]:
                yield from glyphs(child)

    # A script can mask an ordinary space in the original visual word grouping.
    # Split only when source CR/LF and an actual gap both separate root runs.
    size = max(g.y1 - g.y0 for g in group)
    segments, pending, nodes = [], [], []
    reach = float("-inf")
    for node in roots:
        source = sorted(glyphs(node), key=lambda g: g.index)
        if (
            pending
            and _crlf(chars, pending[-1].index, source[0].index)
            and (source[0].x0 - reach >= max(1.5, size * 0.25))
        ):
            segments.append((tuple(pending), text(nodes)))
            pending, nodes, reach = [], [], float("-inf")
        pending.extend(source)
        nodes.append(node)
        reach = max(reach, *(g.x1 for g in source))
    if pending:
        segments.append((tuple(pending), text(nodes)))
    return segments


def repair(layout, memo=None, *, chars=()):
    """Restore detached inline scripts; glyphs are kept, never added or dropped.

    Scripts of lines set larger than the page's body text come first and read
    plainly (``_native_script_markers``); body-size prose follows in ``_prose``.
    """
    if layout.kind not in ("single_column", "two_column", "multi_column", "regional"):
        return layout
    if len(layout.lines) > 10000:
        return layout
    from ._native_script_markers import attach

    restored, large, limited = attach(layout, chars)
    previous = None if memo is None else memo.get("native_inline_script_work")
    result = _prose(restored, memo, chars=chars)
    if not large and not limited:
        return result
    if memo is not None:
        work = memo.get("native_inline_script_work")
        if work is None or work is previous:
            work = memo["native_inline_script_work"] = dict(
                scanned_glyphs=0, joined=(), bridged=(), limited=False
            )
        work["joined"] = tuple(sorted({*work["joined"], *large}))
        work["large_type"] = large
        work["limited"] = work["limited"] or limited
    warning = (
        "native_inline_scripts_restored" if large else "native_inline_scripts_limit_exceeded"
    )
    if warning in result.warnings:
        return result
    return replace(result, warnings=(*result.warnings, warning))


def _prose(layout, memo=None, *, chars=()):
    """Keep physical glyphs; require same-paragraph prose and source adjacency.

    This is not a display-equation parser. Formula blocks and short table cells
    do not qualify as hosts. All edits are deferred until the shared scan fits.
    """
    if layout.kind not in ("single_column", "two_column", "multi_column", "regional"):
        return layout
    if len(layout.lines) > 10000:
        return layout
    candidates = {}
    for line in layout.lines:
        if len(line._groups) != 1 or not _SCRIPT.fullmatch(line.text):
            continue
        group = line._groups[0]
        if not group or len(group) > 4 or "".join(g.char for g in group) != line.text:
            continue
        if any(not g.upright for g in group) or any(
            b.index != a.index + 1 for a, b in zip(group, group[1:])
        ):
            continue
        candidates[id(line)] = line
    if not candidates:
        return layout
    work = dict(scanned_glyphs=0, joined=(), bridged=(), limited=False)
    if memo is not None:
        memo["native_inline_script_work"] = work
    if len(candidates) > MAX_CANDIDATES:
        work["limited"] = True
        return replace(
            layout, warnings=(*layout.warnings, "native_inline_scripts_limit_exceeded")
        )
    changed, removed, blocks, joined, bridged = {}, set(), [], [], []
    for block in layout.paragraphs:
        local = [line for line in block.lines if id(line) in candidates]
        if not local or _joined(block.lines) != block.text:
            blocks.append(block)
            continue
        starts, owners, sizes = {}, {}, {}
        for line in local:
            first = line._groups[0][0].index
            starts.setdefault(first - 1, []).append(line)
            if _crlf(chars, first - 3, first):
                starts.setdefault(first - 3, []).append(line)
        for host in block.lines:
            if id(host) in candidates or len(host._groups) < 4 or host._word_texts:
                continue
            if sum("a" <= c.lower() <= "z" for c in host.text) < 20:
                continue
            for gi, group in enumerate(host._groups):
                work["scanned_glyphs"] += len(group)
                if work["scanned_glyphs"] > MAX_GLYPHS:
                    work["limited"] = True
                    return replace(
                        layout,
                        warnings=(
                            *layout.warnings,
                            "native_inline_scripts_limit_exceeded",
                        ),
                    )
                if len(group) > MAX_WORD_GLYPHS - 4:
                    continue
                for position, base in enumerate(group):
                    for script in starts.get(base.index, ()):
                        small = script._groups[0]
                        if id(host) not in sizes:
                            sizes[id(host)] = median(
                                [g.y1 - g.y0 for run in host._groups for g in run]
                            )
                        size = sizes[id(host)]
                        if not _relation(base, small[0]) or any(
                            not g.upright or g.y1 - g.y0 > size * 0.8 for g in small
                        ):
                            continue
                        if not (
                            host.bbox.y0 - size * 0.4 <= script.bbox.y0
                            and script.bbox.y1 <= host.bbox.y1 + size * 0.4
                        ):
                            continue
                        owners.setdefault(id(script), []).append(
                            (host, gi, position, script)
                        )
        edits = {}
        for options in owners.values():
            if len(options) == 1:
                host, gi, position, script = options[0]
                edits.setdefault(id(host), []).append((gi, position, script))
        for host in block.lines:
            selected = edits.get(id(host))
            if not selected:
                continue
            groups = host._groups
            rendered = {}
            accepted = []
            for gi in sorted({item[0] for item in selected}):
                additions = {
                    position: script
                    for group_no, position, script in selected
                    if group_no == gi
                }
                merged, indices = [], set()
                for position, glyph in enumerate(groups[gi]):
                    merged.append(glyph)
                    if position in additions:
                        small = additions[position]._groups[0]
                        merged.extend(small)
                        indices.update(g.index for g in small)
                if len(merged) > MAX_WORD_GLYPHS:
                    continue
                formatted = _formatted(merged, indices, chars)
                if formatted is None:
                    continue
                rendered[gi] = formatted
                accepted.extend(additions.values())
                bridged.extend(
                    script._groups[0][0].index
                    for position, script in additions.items()
                    if _crlf(
                        chars, groups[gi][position].index, script._groups[0][0].index
                    )
                )
            if not accepted:
                continue
            output = []
            for gi, group in enumerate(groups):
                if gi in rendered:
                    output.extend(rendered[gi])
                else:
                    output.append((group, "".join(g.char for g in group)))
            texts = tuple(text for _, text in output)
            changed[id(host)] = TextLine(
                " ".join(texts),
                union_box([host.bbox, *(line.bbox for line in accepted)]),
                tuple(group for group, _ in output),
                texts,
            )
            removed.update(id(line) for line in accepted)
            joined.extend(g.index for line in accepted for g in line._groups[0])
        lines = tuple(
            changed.get(id(line), line)
            for line in block.lines
            if id(line) not in removed
        )
        blocks.append(
            Paragraph(_joined(lines), block.bbox, lines)
            if lines != block.lines
            else block
        )
    if not joined:
        return layout
    work["joined"] = tuple(sorted(joined))
    work["bridged"] = tuple(sorted(bridged))
    lines = tuple(
        changed.get(id(line), line) for line in layout.lines if id(line) not in removed
    )
    return replace(
        layout,
        paragraphs=tuple(blocks),
        lines=lines,
        markdown="\n\n".join(block.text for block in blocks),
        warnings=(*layout.warnings, "native_inline_scripts_restored"),
    )
