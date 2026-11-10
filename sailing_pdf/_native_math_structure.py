# SPDX-License-Identifier: Apache-2.0
"""Bounded source/geometry reconstruction of explicitly numbered equations."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field, replace
from contextlib import closing
import math
import re
import time

from .paper_columnfix import Box, Paragraph, TextLine, median, union_box
from ._native_math_overlays import aligned
from ._engine import PdfiumError

MAX_EQUATIONS = 8
MAX_EQUATION_GLYPHS = 256
MAX_WORK = 20000
MAX_RULES = 256
MAX_BAR_PIXELS = 32768
_LABEL = re.compile(r"\([0-9]{1,3}[a-z]?\)\Z")
_LABEL_HINT = re.compile(r"\([0-9]{1,3}[a-z]?\)")
_PROSE = re.compile(r"\b(?:and|where|with|otherwise|such|that)\b|[A-Za-z]{4,}")
_LARGE = frozenset("∑∏∫")
_FUNCTIONS = ("argmin", "argmax", "min", "max", "lim", "inf", "sup")


class Uncertain(Exception):
    pass


class Limit(Exception):
    pass


class GeometryNeeded(Exception):
    pass


@dataclass
class Node:
    text: str
    sources: list
    anchor: Box
    kind: str = "char"
    sub: str = ""
    sup: str = ""

    @property
    def height(self):
        return self.anchor.height

    @property
    def cy(self):
        return self.anchor.center_y

    @property
    def first(self):
        return min(g.index for g in self.sources)

    @property
    def last(self):
        return max(g.index for g in self.sources)

    def display(self):
        return (
            self.text
            + ("_{" + self.sub + "}" if self.sub else "")
            + ("^{" + self.sup + "}" if self.sup else "")
        )


@dataclass
class Term:
    text: str
    sources: list = field(default_factory=list)


def _size(nodes):
    values = [
        node.height
        for node in nodes
        if node.text not in _LARGE and node.text not in "()[]{}"
    ]
    if not values:
        values = [node.height for node in nodes]
    top = max(values)
    return median([value for value in values if value >= top * 0.8])


def _fraction_hint(nodes):
    height = _size(nodes)
    for equal in nodes:
        if equal.text != "=":
            continue
        right = [
            n
            for n in nodes
            if n.anchor.x0 >= equal.anchor.x1 - height * 0.3
            and n.height >= height * 0.85
        ]
        if any(n.cy < equal.cy - height * 0.5 for n in right) and any(
            n.cy > equal.cy + height * 0.5 for n in right
        ):
            return True
    return False


def _candidate(block):
    if (
        getattr(block, "preformatted", False)
        or getattr(block, "math_structured", False)
        or not _LABEL_HINT.search(block.text)
        or len(_PROSE.findall(block.text)) >= 3
    ):
        return None
    count = sum(len(group) for line in block.lines for group in line._groups)
    if not 8 <= count <= MAX_EQUATION_GLYPHS:
        return None
    groups = [group for line in block.lines for group in line._groups]
    labels = [
        group for group in groups if _LABEL.fullmatch("".join(g.char for g in group))
    ]
    if not labels:
        return None
    label = max(labels, key=lambda group: min(g.x0 for g in group))
    chosen = {g.index for g in label}
    body = [g for group in groups for g in group if g.index not in chosen]
    # Mixed prose is retained until its mathematical/text roles are known.
    if any(
        not (
            ord(g.char) < 0x300
            or 0x370 <= ord(g.char) <= 0x3FF
            or 0x2000 <= ord(g.char) <= 0x2BFF
            or 0x1D400 <= ord(g.char) <= 0x1D7FF
        )
        for g in body
        if len(g.char) == 1
    ):
        return None
    if not body or not any(
        g.char in _LARGE or "\u0370" <= g.char <= "\u03ff" for g in body
    ):
        return None
    if min(g.x0 for g in label) - max(g.x1 for g in body) < max(
        2, median([g.y1 - g.y0 for g in label]) * 0.8
    ):
        return None
    return body, tuple(label)


def _atoms(glyphs, pairs):
    original = {g.index: g for g in glyphs}
    if len(original) != len(glyphs):
        raise Uncertain("duplicate_source_index")
    for glyph in glyphs:
        if (
            not glyph.upright
            or len(glyph.char) != 1
            or not glyph.char.isprintable()
            or not all(
                math.isfinite(v) for v in (glyph.x0, glyph.y0, glyph.x1, glyph.y1)
            )
            or glyph.x1 <= glyph.x0
            or glyph.y1 <= glyph.y0
        ):
            raise Uncertain("unsupported_source_geometry")
    replacements, skipped = {}, set()
    for first, second, value in pairs:
        if first not in original or second not in original:
            continue
        slash, equal = original[first], original[second]
        if (
            value != "≠"
            or slash.char != "6"
            or equal.char != "="
            or not aligned(slash, equal)
        ):
            raise Uncertain("unverified_overlay")
        replacements[min(first, second)] = Node(value, [slash, equal], equal.bbox)
        skipped.add(max(first, second))
    return [
        replacements.get(g.index) or Node(g.char, [g], g.bbox)
        for g in sorted(glyphs, key=lambda glyph: glyph.index)
        if g.index not in skipped
    ]


class Parser:
    def __init__(self, chars, rules, work, visible=None):
        self.chars, self.rules, self.work, self.visible = chars, rules, work, visible

    def charge(self, count):
        self.work["spent"] += count
        if self.work["spent"] > MAX_WORK:
            raise Limit

    def script(self, nodes, depth):
        height = _size(nodes)
        main = sorted(n.cy for n in nodes if n.height >= height * 0.82)
        centers, rows = [], []
        for center in main:
            if not centers or center - centers[-1] > max(0.8, height * 0.4):
                centers.append(center)
            else:
                centers[-1] = (centers[-1] + center) / 2
        if len(centers) > 3:
            raise Uncertain("too_many_limit_rows")
        rows = [[] for _ in centers]
        for node in nodes:
            distances = sorted(
                (abs(node.cy - center), i) for i, center in enumerate(centers)
            )
            if len(distances) > 1 and distances[1][0] - distances[0][0] <= height * 0.1:
                raise Uncertain("ambiguous_script_row")
            rows[distances[0][1]].append(node)
        texts = [
            "".join(
                t.text
                for t in self.expression(
                    sorted(row, key=lambda n: n.first), depth + 1, False
                )
            )
            for row in rows
        ]
        return texts[0] if len(texts) == 1 else "\\substack{" + "\\\\".join(texts) + "}"

    def fraction(self, nodes, depth):
        if not _fraction_hint(nodes):
            return nodes
        if self.rules is None:
            raise GeometryNeeded
        if len(self.rules) > MAX_RULES:
            raise Limit
        height = _size(nodes)
        whole = union_box([n.anchor for n in nodes])
        options = []
        for y, left, right in self.rules:
            if not (
                whole.y0 < y < whole.y1
                and whole.x0 <= left < right <= whole.x1 + 0.5
                and right - left >= max(3, height * 0.4)
            ):
                continue
            above, below = [], []
            for node in nodes:
                self.charge(1)
                box = union_box([g.bbox for g in node.sources])
                if not left - 0.2 <= (box.x0 + box.x1) / 2 <= right + 0.2:
                    continue
                if box.y1 <= y - 0.1:
                    above.append(node)
                elif box.y0 >= y + 0.1:
                    below.append(node)
            if not above or not below:
                continue
            upper, lower = (
                union_box([n.anchor for n in part]) for part in (above, below)
            )
            center = (left + right) / 2
            if (
                max(abs((b.x0 + b.x1) / 2 - center) for b in (upper, lower))
                > max(1, height * 0.45)
                or lower.y1 - upper.y0 > height * 4
            ):
                continue
            options.append((y, left, right, above, below))
        if len(options) != 1:
            raise Uncertain("missing_or_ambiguous_fraction_rule")
        y, left, right, above, below = options[0]
        if self.visible is not None and not self.visible((y, left, right)):
            raise Uncertain("fraction_rule_not_visible")
        sources = [g for n in (*above, *below) for g in n.sources]
        numerator = "".join(t.text for t in self.expression(above, depth + 1, False))
        denominator = "".join(t.text for t in self.expression(below, depth + 1, False))
        covered = {g.index for g in sources}
        fraction = Node(
            "\\frac{" + numerator + "}{" + denominator + "}",
            sources,
            Box(left, y - height / 2, right, y + height / 2),
            "fraction",
        )
        self.work["fractions"] += 1
        return sorted(
            [n for n in nodes if not any(g.index in covered for g in n.sources)]
            + [fraction],
            key=lambda n: n.first,
        )

    def operator(self, nodes, index, height, depth):
        first = nodes[index]
        count, name = 0, ""
        if first.text in _LARGE:
            count, name = 1, first.text
        else:
            for function in _FUNCTIONS:
                run = nodes[index : index + len(function)]
                if (
                    len(run) == len(function)
                    and "".join(n.text for n in run) == function
                    and all(abs(n.cy - first.cy) <= height * 0.15 for n in run)
                    and all(b.first == a.last + 1 for a, b in zip(run, run[1:]))
                ):
                    count, name = len(function), function
                    break
        if not count:
            return None
        main = nodes[index : index + count]
        anchor = union_box([n.anchor for n in main])
        lower, upper, end = [], [], index + count
        while end < len(nodes):
            node = nodes[end]
            self.charge(1)
            dy = node.cy - anchor.center_y
            if (
                node.height > height * 0.82
                or not height * 0.14 <= abs(dy) <= height * 3
                or not anchor.x0 - height * 2
                <= node.anchor.x0
                <= anchor.x1 + height * 2
            ):
                break
            (lower if dy > 0 else upper).append(node)
            end += 1
        if not lower and not upper and name not in _LARGE:
            return None
        consumed = nodes[index:end]
        result = Node(
            name, [g for n in consumed for g in n.sources], anchor, "operator"
        )
        result.sub = self.script(lower, depth) if lower else ""
        result.sup = self.script(upper, depth) if upper else ""
        self.work["limits"] += int(bool(lower or upper))
        return result, end

    def expression(self, nodes, depth=0, fractions=True):
        self.charge(len(nodes))
        if not nodes or depth > 4:
            raise Uncertain("unsupported_depth")
        if fractions:
            nodes = self.fraction(nodes, depth)
        elif _fraction_hint(nodes):
            raise Uncertain("nested_fraction_requires_more_evidence")
        height = _size(nodes)
        if any(n.text in "()[]{}" and n.height > height * 1.5 for n in nodes):
            raise Uncertain("stretchy_delimiter_requires_more_evidence")
        normal = [
            n.cy for n in nodes if n.height >= height * 0.82 and n.text not in _LARGE
        ]
        baseline = median(normal) if normal else median([n.cy for n in nodes])
        roots, index = [], 0
        while index < len(nodes):
            self.charge(1)
            operator = self.operator(nodes, index, height, depth)
            if operator:
                node, index = operator
            else:
                node = nodes[index]
                if (
                    roots
                    and node.kind == "char"
                    and node.height <= height * 0.82
                    and abs(node.cy - roots[-1].cy) >= height * 0.14
                ):
                    parent = roots[-1]
                    if (
                        not parent.anchor.x0 - height * 0.25
                        <= node.anchor.x0
                        <= parent.anchor.x1 + height * 0.9
                    ):
                        raise Uncertain("unattached_script")
                    role = "sub" if node.cy > parent.cy else "sup"
                    run, end = [], index
                    while end < len(nodes):
                        child = nodes[end]
                        self.charge(1)
                        if (
                            child.kind != "char"
                            or child.height > height * 0.82
                            or (child.cy > parent.cy) != (role == "sub")
                            or not height * 0.14
                            <= abs(child.cy - parent.cy)
                            <= height * 3
                        ):
                            break
                        run.append(child)
                        end += 1
                    if not run or getattr(parent, role):
                        raise Uncertain("ambiguous_script_attachment")
                    sources = [g for n in run for g in n.sources]
                    setattr(parent, role, self.script(run, depth))
                    parent.sources.extend(sources)
                    self.work["scripts"] += 1
                    index = end
                    continue
                if node.kind == "char" and abs(node.cy - baseline) > height * 0.5:
                    raise Uncertain("unassigned_vertical_run")
                index += 1
            if roots and node.anchor.x0 < roots[-1].anchor.x1 - max(0.5, height * 0.3):
                raise Uncertain("nonmonotone_or_unverified_overlap")
            roots.append(node)
        terms, previous = [], None
        for node in roots:
            space = (
                previous is not None
                and 0 < node.first - previous.last <= 6
                and any(c in " \t" for c in self.chars[previous.last + 1 : node.first])
            )
            boundary = (
                not terms
                or node.kind in ("operator", "fraction")
                or (previous is not None and previous.kind in ("operator", "fraction"))
                or space
            )
            if node.text[:1] in ",.;:)]}":
                boundary = not terms
            if boundary:
                terms.append(Term("", []))
            terms[-1].text += node.display()
            terms[-1].sources.extend(node.sources)
            previous = node
        return terms


def _bar_probe(page, work):
    from .paper_columnfix import page_size

    width, height = page_size(page)
    deadline = time.monotonic() + 2

    def visible(rule):
        y, left, right = rule
        scale = 4
        x0, x1 = (
            max(0, math.floor((left + 0.5) * scale)),
            min(math.floor(width * scale), math.ceil((right - 0.5) * scale)),
        )
        y0, y1 = (
            max(0, math.floor((y - 1.5) * scale)),
            min(math.floor(height * scale), math.ceil((y + 1.5) * scale)),
        )
        crop = (x0 / scale, height - y1 / scale, width - x1 / scale, y0 / scale)
        margins = tuple(math.ceil(value * scale) for value in crop)
        w, h = (
            math.ceil(width * scale) - margins[0] - margins[2],
            math.ceil(height * scale) - margins[1] - margins[3],
        )
        if (
            min(w, h) <= 2
            or work["bar_probes"] >= MAX_EQUATIONS
            or work["bar_pixels"] + w * h > MAX_BAR_PIXELS
            or time.monotonic() > deadline
        ):
            raise Limit
        work["bar_pixels"] += w * h
        work["bar_probes"] += 1
        bitmap = page.render(scale=scale, crop=crop, may_draw_forms=False)
        try:
            if bitmap.width != w or bitmap.height != h or time.monotonic() > deadline:
                raise Limit
            with (
                closing(bitmap.to_pil()) as view,
                closing(view.convert("RGB")) as image,
            ):
                pixels = image.load()
                try:
                    valid = []
                    for x in range(w):
                        top, bottom = pixels[x, 0], pixels[x, h - 1]
                        if sum(abs(a - b) for a, b in zip(top, bottom)) <= 60:
                            valid.append(
                                (x, tuple((a + b) / 2 for a, b in zip(top, bottom)))
                            )
                    if len(valid) < w * 0.8:
                        return False
                    for row in range(1, h - 1):
                        if time.monotonic() > deadline:
                            raise Limit
                        contrast = sum(
                            sum(abs(a - b) for a, b in zip(pixels[x, row], background))
                            >= 120
                            for x, background in valid
                        )
                        if contrast >= len(valid) * 0.85:
                            return True
                    return False
                finally:
                    del pixels
        finally:
            bitmap.warn_on_close = False
            bitmap.close()

    return visible


def repair(page, layout, *, chars=(), overlays=(), rules=None, memo=None):
    if not _LABEL_HINT.search(layout.markdown):
        return layout
    selected = [
        (block, candidate)
        for block in layout.paragraphs
        if (candidate := _candidate(block))
    ]
    if not selected:
        return layout
    work = dict(
        spent=0,
        fractions=0,
        limits=0,
        scripts=0,
        restored=(),
        reasons=(),
        limited=False,
        bar_probes=0,
        bar_pixels=0,
    )
    if memo is not None:
        memo["native_math_structure_work"] = work
    changed, line_map, reasons, restored = {}, {}, [], []
    warnings = list(layout.warnings)
    if len(selected) > MAX_EQUATIONS:
        work["limited"] = True
        return replace(
            layout, warnings=(*layout.warnings, "native_math_structure_limit_exceeded")
        )
    cached_rules = (
        rules if rules is not None else (memo or {}).get("native_math_structure_rules")
    )
    visible = _bar_probe(page, work) if hasattr(page, "render") else None
    for block, (body, label) in selected:
        previous_counts = tuple(
            work[name] for name in ("fractions", "limits", "scripts")
        )
        try:
            parser = Parser(chars, cached_rules, work, visible)
            parser.charge(len(body))  # Admission precedes path reads.
            nodes = _atoms(body, overlays)
            if _fraction_hint(nodes) and cached_rules is None:
                if not hasattr(page, "render"):
                    raise GeometryNeeded
                from .tables import ruling_edges

                horizontal, _vertical, limited = ruling_edges(page)
                if limited:
                    raise Limit
                cached_rules = tuple(horizontal)
                if len(cached_rules) <= MAX_RULES and memo is not None:
                    memo["native_math_structure_rules"] = cached_rules
                parser.rules = cached_rules
            terms = parser.expression(nodes)
            if (
                tuple(work[name] for name in ("fractions", "limits", "scripts"))
                == previous_counts
            ):
                continue  # No structural change warrants rebuilding this block.
            terms.append(Term("".join(g.char for g in label), list(label)))
            if Counter(g.index for term in terms for g in term.sources) != Counter(
                g.index for g in (*body, *label)
            ):
                raise Uncertain("source_ownership_mismatch")
            text = " ".join(term.text for term in terms)
            line = TextLine(
                text,
                block.bbox,
                tuple(
                    tuple(sorted(term.sources, key=lambda g: g.index)) for term in terms
                ),
                tuple(term.text for term in terms),
            )
            rebuilt = Paragraph(text, block.bbox, (line,))
            object.__setattr__(rebuilt, "math_structured", True)
            changed[id(block)] = rebuilt
            line_map.update((id(old), line) for old in block.lines)
            restored.append("".join(g.char for g in label))
        except GeometryNeeded:
            for name, value in zip(("fractions", "limits", "scripts"), previous_counts):
                work[name] = value
            warnings.append("native_math_geometry_needed")
            reasons.append("fraction_needs_native_rules")
        except Limit:
            for name, value in zip(("fractions", "limits", "scripts"), previous_counts):
                work[name] = value
            warnings.append("native_math_structure_limit_exceeded")
            work["limited"] = True
            break
        except Uncertain as error:
            for name, value in zip(("fractions", "limits", "scripts"), previous_counts):
                work[name] = value
            warnings.append("native_math_structure_uncertain")
            reasons.append(str(error))
        except (AttributeError, OSError, ValueError, OverflowError, PdfiumError):
            for name, value in zip(("fractions", "limits", "scripts"), previous_counts):
                work[name] = value
            warnings.append("native_math_structure_uncertain")
            reasons.append("math_geometry_unavailable")
    work["restored"], work["reasons"] = tuple(restored), tuple(reasons)
    if changed:
        warnings.append("native_math_structure_restored")
    warnings = tuple(dict.fromkeys(warnings))
    if not changed:
        return (
            layout
            if warnings == layout.warnings
            else replace(layout, warnings=warnings)
        )
    blocks = tuple(changed.get(id(block), block) for block in layout.paragraphs)
    lines, seen = [], set()
    for old in layout.lines:
        line = line_map.get(id(old), old)
        if id(line) not in seen:
            lines.append(line)
            seen.add(id(line))
    return replace(
        layout,
        paragraphs=blocks,
        lines=tuple(lines),
        markdown="\n\n".join(block.text for block in blocks),
        warnings=warnings,
    )
