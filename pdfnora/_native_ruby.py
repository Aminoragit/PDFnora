# SPDX-License-Identifier: Apache-2.0
"""Order a source-confirmed phonetic guide after its unchanged body line."""

from __future__ import annotations

import re

from .paper_columnfix import Paragraph

_KANA = re.compile("[\u3041-\u3096\u30a1-\u30fa]{1,8}\\Z")


def order_lines(blocks, lines, chars, *, limit=200000, _work=None):
    """Same-paragraph, single-Han ruby only; preserve every glyph and its box.

    Plain text retains the complete body before its phonetic guide. It does not
    synthesize brackets or claim inline ruby markup/morphological segmentation.
    """
    work = {} if _work is None else _work
    work.update(spent=0, limit=limit, limited=False, moved=0)
    if len(lines) > 2000 or len(chars) > 100000:
        return blocks, lines
    candidates = [line for line in lines if _KANA.fullmatch(line.text.strip()) and line._groups]
    if not candidates:
        return blocks, lines
    if len(candidates) > 32:
        work["limited"] = True
        return blocks, lines
    if len(lines) > limit:
        work["limited"] = True
        return blocks, lines
    work["spent"] = len(lines)
    candidate_ids = {id(line) for line in candidates}
    line_ids = {id(line) for line in lines}
    moves = {}
    for block in blocks:
        local = [line for line in block.lines if id(line) in candidate_ids]
        if not local:
            continue
        # Rebuilding a paragraph must not undo hyphenation or other text joins.
        if block.text != " ".join(line.text for line in block.lines):
            continue
        for ruby in local:
            guides = [g for group in ruby._groups for g in group]
            if (
                not guides
                or any(not g.upright or len(g.char) != 1 for g in guides)
                or "".join(g.char for g in guides) != ruby.text.strip()
            ):
                continue
            rmin, rmax = min(g.index for g in guides), max(g.index for g in guides)
            owners = []
            for body in block.lines:
                if (
                    body is ruby
                    or id(body) not in line_ids
                    or body.bbox.height < ruby.bbox.height / 0.65
                ):
                    continue
                cost = sum(len(group) for group in body._groups) + len(guides)
                if work["spent"] + cost > limit:
                    work["limited"] = True
                    return blocks, lines
                work["spent"] += cost
                members = [g for group in body._groups for g in group]
                for base, next_glyph in zip(members, members[1:]):
                    if (
                        not base.upright
                        or len(base.char) != 1
                        or not "\u3400" <= base.char <= "\u9fff"
                        or not base.index < rmin <= rmax < next_glyph.index
                        or not 0 <= base.index < next_glyph.index < len(chars)
                        or next_glyph.index - base.index > 32
                        or chars[base.index] != base.char
                        or chars[next_glyph.index] != next_glyph.char
                    ):
                        continue
                    height = base.y1 - base.y0
                    center = (ruby.bbox.x0 + ruby.bbox.x1) / 2
                    if not (
                        height > 0
                        and ruby.bbox.height <= height * 0.65
                        and 0 <= base.y0 - ruby.bbox.y1 <= height * 0.35
                        and base.x0 <= center <= base.x1
                        and ruby.bbox.width <= max(0, base.x1 - base.x0) * 3
                        and abs(next_glyph.cy - base.cy) <= height * 0.25
                        and -height * 0.2 <= next_glyph.x0 - base.x1 <= height * 0.6
                    ):
                        continue
                    guide_ids = {g.index for g in guides}
                    if any(chars[g.index] != g.char for g in guides) or any(
                        i not in guide_ids and c and not c.isspace()
                        for i, c in enumerate(
                            chars[base.index + 1 : next_glyph.index], base.index + 1
                        )
                    ):
                        continue
                    owners.append(body)
            if len(owners) == 1:
                moves[id(ruby)] = owners[0]
    if not moves:
        return blocks, lines
    attached = {}
    for ruby in lines:
        body = moves.get(id(ruby))
        if body is not None:
            attached.setdefault(id(body), []).append(ruby)

    def reordered(original):
        result = []
        for line in original:
            if id(line) in moves:
                continue
            result.append(line)
            result.extend(attached.get(id(line), ()))
        return tuple(result)

    result = []
    for block in blocks:
        if any(id(line) in moves for line in block.lines):
            ordered = reordered(block.lines)
            result.append(Paragraph(" ".join(line.text for line in ordered), block.bbox, ordered))
        else:
            result.append(block)
    work["moved"] = len(moves)
    return tuple(result), reordered(lines)
