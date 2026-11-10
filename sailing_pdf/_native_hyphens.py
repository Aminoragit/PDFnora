# SPDX-License-Identifier: Apache-2.0
"""Recover physically drawn hyphens hidden by PDFium's line-wrap sentinel."""

from __future__ import annotations

import math

from ._engine import PdfiumError, pdfium_raw as raw

MAX_HYPHENS = 64


def restore(textpage, glyphs, chars, matrix, rotation, max_width, max_height):
    # GetText() can expose U+FFFE where GetUnicode() returns U+0002. Neither
    # value alone proves a hyphen; confirm the native character flag and box.
    candidates = []
    for index, char in enumerate(chars):
        if char in ("\ufffe", "\x02"):
            candidates.append(index)
            if len(candidates) > MAX_HYPHENS:
                return glyphs, chars
    if not candidates:
        return glyphs, chars
    from .paper_columnfix import Glyph, UPRIGHT_DEGREES, apply_rect

    owned = {g.index for g in glyphs}
    recovered = []
    try:
        for index in candidates:
            if index in owned or raw.FPDFText_IsHyphen(textpage, index) != 1:
                continue
            rect = raw.FS_RECTF()
            if not raw.FPDFText_GetLooseCharBox(textpage, index, rect):
                continue
            box = apply_rect(matrix, (rect.left, rect.bottom, rect.right, rect.top))
            if (
                not all(math.isfinite(v) for v in box)
                or not 0 < box[2] - box[0] <= max_width
                or not 0 < box[3] - box[1] <= max_height
            ):
                continue
            angle = raw.FPDFText_GetCharAngle(textpage, index)
            if not math.isfinite(angle) or angle < 0:
                continue
            degrees = (math.degrees(angle) + rotation) % 360
            upright = degrees <= UPRIGHT_DEGREES or degrees >= 360 - UPRIGHT_DEGREES
            recovered.append(Glyph(index, "-", *box, upright))
    except (AttributeError, PdfiumError):
        return glyphs, chars  # No partial recovery on metadata failure.
    if not recovered:
        return glyphs, chars
    updated = list(chars)
    for glyph in recovered:
        updated[glyph.index] = "-"
    return sorted((*glyphs, *recovered), key=lambda g: g.index), updated
