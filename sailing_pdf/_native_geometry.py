# SPDX-License-Identifier: Apache-2.0
"""Normalize native coordinate units and quarter turns without rendering or OCR."""
from __future__ import annotations

import math
from collections import Counter

from ._engine import pdfium_raw
from .paper_columnfix import (Glyph, LayoutResult, Paragraph, TextLine,
                              page_size, union_box, median)


def coordinate_scale(glyphs):
    """Bounded type-size probe keeps absolute point heuristics in a usable range."""
    if not glyphs:
        return 1.
    stride = max(1, math.ceil(len(glyphs) / 64))
    sizes = [(g.y1 - g.y0 if g.upright else g.x1 - g.x0) for g in glyphs[::stride]]
    typical = median(sizes)
    return 9. / typical if 0 < typical < 4 or typical > 64 else 1.


def geometry_candidate(page, glyphs, scale, forward=None):
    from .paper_columnfix import _reads_left_to_right
    if not glyphs:
        return False
    if scale != 1. or page.get_rotation():
        return True
    if not (_reads_left_to_right(glyphs) if forward is None else forward):
        return True
    # "No evidence against horizontal" is not positive direction evidence.
    # Sparse single-letter table cells can have no adjacent text-array indices.
    for first, second in zip(glyphs[:64], glyphs[1:65]):
        if second.index != first.index + 1:
            continue
        distance = max(abs((second.x0 + second.x1 - first.x0 - first.x1) / 2),
                       abs(second.cy - first.cy))
        size = max(first.x1 - first.x0, first.y1 - first.y0,
                   second.x1 - second.x0, second.y1 - second.y0)
        if .5 <= distance <= size * 2.5:
            return False
    return True


def _quarter(page, glyphs, scale=1.):
    if len(glyphs) < 4:
        return None
    votes = Counter()
    stride = max(1, len(glyphs) // 512)
    for position in range(0, len(glyphs) - 1, stride):
        first, second = glyphs[position:position + 2]
        if second.index != first.index + 1:
            continue
        dx = (second.x0 + second.x1 - first.x0 - first.x1) / 2
        dy = second.cy - first.cy
        distance = max(abs(dx), abs(dy))
        size = max(first.x1 - first.x0, first.y1 - first.y0,
                   second.x1 - second.x0, second.y1 - second.y0)
        if distance < .5 / scale or distance > size * 2.5:
            continue
        if abs(dy) <= abs(dx) * .25:
            votes[0 if dx > 0 else 180] += 1
        elif abs(dx) <= abs(dy) * .25:
            votes[90 if dy > 0 else 270] += 1
    proposed = None
    if votes:
        angle, count = votes.most_common(1)[0]
        if count >= 6:
            if not angle or count < sum(votes.values()) * .90:
                return None
            proposed = angle
    # Vertical upright CJK and right-to-left scripts must retain content order.
    # Their glyph baselines are not turned, even when their advances are vertical
    # or leftwards. Only bounded native angle evidence permits normalization.
    textpage = page.get_textpage()
    try:
        baselines, total = Counter(), 0
        stride = max(1, len(glyphs) // 32)
        for glyph in glyphs[::stride][:32]:
            raw = pdfium_raw.FPDFText_GetCharAngle(textpage.raw, glyph.index)
            if not math.isfinite(raw) or raw < 0:
                continue
            visible = (math.degrees(raw) + page.get_rotation()) % 360
            nearest = round(visible / 90) * 90
            total += 1
            if abs(visible - nearest) <= 3:
                baselines[nearest % 360] += 1
        if not baselines or total < 4:
            return None
        angle, count = baselines.most_common(1)[0]
        return angle if (angle and count >= total * .90
                         and (proposed is None or angle == proposed)) else None
    finally:
        textpage.close()


def native_frame(page, glyphs, *, scale=1.):
    from ._ocr_geometry import Frame
    angle = _quarter(page, glyphs, scale) or 0
    if not angle and scale == 1.:
        return None
    width, height = page_size(page)
    matrix = {0: (1., 0., 0., 1., 0., 0.),
              90: (0., -1., 1., 0., 0., width),
              180: (-1., 0., 0., -1., width, height),
              270: (0., 1., -1., 0., height, 0.)}[angle]
    matrix = tuple(value * scale for value in matrix)
    reading_size = (height, width) if angle in (90, 270) else (width, height)
    reading_size = tuple(value * scale for value in reading_size)
    a, b, c, d, e, f = matrix
    determinant = a * d - b * c
    inverse = (d / determinant, -b / determinant, -c / determinant, a / determinant,
               (c * f - d * e) / determinant, (b * e - a * f) / determinant)
    return Frame((width, height), reading_size, matrix, inverse, angle)


def normalized_glyphs(glyphs, frame):
    result = []
    for glyph in glyphs:
        box = frame.to_reading(glyph.bbox)
        result.append(Glyph(glyph.index, glyph.char, box.x0, box.y0, box.x1, box.y1,
                            True if frame.angle else glyph.upright))
    return result


def corrected_layout(page, number, settings, prepared, excluded_boxes, excluded_glyphs, *, scale=1., frame=None):
    from .paper_columnfix import _analyze, _reads_left_to_right
    glyphs, chars = prepared
    frame = native_frame(page, glyphs, scale=scale) if frame is None else frame
    if frame is None:
        return None
    scale = math.hypot(*frame.forward[:2])
    angle = frame.angle
    normalized = normalized_glyphs(glyphs, frame)
    if not _reads_left_to_right(normalized):
        return None
    class ReadingPage:
        def get_bbox(self):
            return 0., 0., *frame.size
        def get_rotation(self):
            return 0
    layout = _analyze(ReadingPage(), number, settings,
                      tuple(frame.to_reading(box) for box in excluded_boxes),
                      (normalized, chars), excluded_glyphs, _normalized=True)
    original = {glyph.index: glyph for glyph in glyphs}
    mapped = {}
    def physical(line):
        if id(line) not in mapped:
            groups = tuple(tuple(original[glyph.index] for glyph in group) for group in line._groups)
            boxes = [glyph.bbox for group in groups for glyph in group]
            mapped[id(line)] = TextLine(line.text, union_box(boxes), groups)
        return mapped[id(line)]
    paragraphs = []
    for block in layout.paragraphs:
        lines = tuple(physical(line) for line in block.lines)
        paragraphs.append(Paragraph(block.text, union_box([line.bbox for line in lines]), lines))
    warnings = (*layout.warnings, *(['text_orientation_corrected'] if angle else []),
                *(['text_scale_normalized'] if scale != 1. else []))
    return LayoutResult(number, 'rotated_text' if angle else layout.kind,
                        None if angle or layout.split_x is None else layout.split_x / scale,
                        layout.confidence, layout.markdown,
                        tuple(physical(line) for line in layout.lines),
                        warnings, tuple(paragraphs))
