# SPDX-License-Identifier: Apache-2.0
"""Whitespace partitioning for changing columns and OCR line boxes."""
from __future__ import annotations

from .paper_columnfix import Paragraph, median, paragraph_blocks

MAX_GLYPH_COMPARISONS = 4_000_000


def _gap(lines, axis):
    start, end = ("x0", "x1") if axis == "x" else ("y0", "y1")
    ordered = sorted(lines, key=lambda line: getattr(line.bbox, start))
    reach = getattr(ordered[0].bbox, end)
    best, position = 0.0, 0
    for i, line in enumerate(ordered[1:], 1):
        distance = getattr(line.bbox, start) - reach
        if distance > best:
            best, position = distance, i
        reach = max(reach, getattr(line.bbox, end))
    return best, ordered[:position], ordered[position:]


def spatial_blocks(lines, settings):
    """Recursive XY cuts; each line is emitted exactly once, with bounded depth.

    A cut exists only through actual whitespace, so a spanning heading divides
    the page into horizontal regions before their independent columns are read.
    """
    cuts = []

    def visit(region, depth=0):
        if len(region) < 2 or depth >= 32:
            return paragraph_blocks(region, settings)
        height = median([max(1.0, line.bbox.height) for line in region])
        xgap, left, right = _gap(region, "x")
        ygap, above, below = _gap(region, "y")
        if xgap >= max(6.0, height * 0.7) and len(left) >= 2 and len(right) >= 2:
            cuts.append((max(line.bbox.x1 for line in left)
                         + min(line.bbox.x0 for line in right)) / 2)
            return visit(left, depth + 1) + visit(right, depth + 1)
        if ygap >= max(3.0, height * 0.65):
            return visit(above, depth + 1) + visit(below, depth + 1)
        # No whitespace supports an inferred column boundary. Keep visual rows.
        return [Paragraph(line.text, line.bbox, (line,)) for line in
                sorted(region, key=lambda line: (line.y, line.bbox.x0))]

    if not lines:
        return [], []
    return visit(list(lines)), cuts


def changing_columns(lines, settings):
    """Use regional ordering only when horizontal regions have different gutters."""
    if len(lines) < settings.minimum_column_lines * 2 or len(lines) > 10_000:
        return None
    regions = []

    def bands(region, depth=0):
        if len(region) < settings.minimum_column_lines:
            return
        height = median([max(1.0, line.bbox.height) for line in region])
        gap, above, below = _gap(region, "y")
        if gap > height * 1.4 and depth < 16:
            bands(above, depth + 1)
            bands(below, depth + 1)
        else:
            regions.append(region)

    bands(list(lines))
    if len(regions) < 2:
        return None
    signatures = []
    for region in regions:
        prose = sum(len(line.text.split()) >= 5 or sum(ord(c) > 0x2FFF for c in line.text) >= 14
                    for line in region)
        if prose < len(region) / 2:
            return None  # Short table cells retain their established row order.
        _blocks, cuts = spatial_blocks(region, settings)
        signatures.append(tuple(round(cut / 18) for cut in sorted(cuts)))
    if len(set(signatures)) > 1:
        return spatial_blocks(lines, settings)[0]
    return None


def clean_glyphs(glyphs, *, page=None, chars=(), cluster_metadata=None):
    """Remove only same-character overprints within 0.3 pt; preserve other overlaps.

    Neighboring spatial hash cells avoid quadratic comparisons and handle text
    drawn twice (synthetic bold, duplicated hidden layers), in any content order.
    With a native page, shared-origin Unicode pieces survive; known ligatures
    do not count as ambiguous overlap. Ownership queries are lazy and bounded.
    """
    # Ordinary PDFs avoid the neighborhood pass and its temporary objects.
    seen = set()
    for glyph in glyphs:
        key = (round(glyph.x0), round(glyph.y0))
        if key in seen:
            break
        seen.add(key)
    else:
        return glyphs, 0, False
    del seen
    if page is None:
        return _clean_nearby(glyphs)
    from ._native_text_clusters import SharedGlyphs
    with SharedGlyphs(page, chars, metadata=cluster_metadata) as clusters:
        return _clean_nearby(glyphs, clusters)


def _clean_nearby(glyphs, clusters=None):
    cells, kept, duplicates, overlap = {}, [], 0, False
    budget = MAX_GLYPH_COMPARISONS
    get, empty = cells.get, ()
    for glyph in glyphs:
        x, y = round(glyph.x0), round(glyph.y0)
        # The 3x3 neighbor cells, dx outer and dy inner, in one flat list built
        # without per-glyph generators; len(near) is the sum of their sizes.
        xm, xp, ym, yp, here = x - 1, x + 1, y - 1, y + 1, get((x, y))
        near = [*get((xm, ym), empty), *get((xm, y), empty), *get((xm, yp), empty),
                *get((x, ym), empty), *(here or empty), *get((x, yp), empty),
                *get((xp, ym), empty), *get((xp, y), empty), *get((xp, yp), empty)]
        budget -= len(near)
        if budget < 0:
            # Bound cumulative neighborhood work on dense overlapping glyphs.
            # Preserve the input and flag the ambiguous overlap.
            return glyphs, 0, True
        duplicate = False
        for other in near:
            if max(abs(glyph.x0 - other.x0), abs(glyph.y0 - other.y0),
                   abs(glyph.x1 - other.x1), abs(glyph.y1 - other.y1)) <= 0.3:
                cluster = clusters(glyph, other) if clusters is not None else 0
                if cluster:
                    if cluster == 1:
                        overlap = True
                    continue
                if glyph.char == other.char:
                    duplicate = True
                    break
                overlap = True
        if duplicate:
            duplicates += 1
        else:
            kept.append(glyph)
            # Limit per-cell work for hostile stacks of differently sized glyphs.
            # `here` is this glyph's own cell or None; near holds a copy of it.
            if here is None:
                cells[(x, y)] = [glyph]
            elif len(here) < 16:
                here.append(glyph)
            else:
                overlap = True
    return kept, duplicates, overlap
