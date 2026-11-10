# SPDX-License-Identifier: Apache-2.0
"""Lazy, bounded ownership checks for Unicode pieces sharing a native glyph."""

from __future__ import annotations

import ctypes
import math
import unicodedata

from ._engine import PdfiumError, pdfium_raw as raw

MAX_CLUSTER_CHARACTERS = 512
_LIGATURES = frozenset(unicodedata.normalize("NFKD", chr(i)) for i in range(0xFB00, 0xFB07))


class PreparedCharacters(tuple):
    """The existing two-item prepared tuple, with scalar cluster metadata only."""

    def __new__(cls, glyphs, chars, metadata):
        result = super().__new__(cls, (glyphs, chars))
        result.cluster_metadata = metadata
        return result


def prepare(textpage, glyphs, chars):
    """Reuse the already-open text page for adjacent native ligature pieces.

    Other overlaps retain lazy ownership checks. The sidecar contains only
    object identity integers and coordinates, never native text/page handles.
    """
    previous = None
    with SharedGlyphs(None, chars, textpage=textpage) as clusters:
        for glyph in glyphs:
            if (
                previous is not None
                and previous.char in ("f", "s")
                and previous.char + glyph.char in _LIGATURES
                and 0 < glyph.index - previous.index <= 2
                and max(
                    abs(glyph.x0 - previous.x0),
                    abs(glyph.y0 - previous.y0),
                    abs(glyph.x1 - previous.x1),
                    abs(glyph.y1 - previous.y1),
                )
                <= 1e-5
            ):
                clusters._metadata(previous.index)
                clusters._metadata(glyph.index)
            previous = glyph
    if not clusters.cache:
        return glyphs, chars
    return PreparedCharacters(glyphs, chars, clusters.cache)


class SharedGlyphs:
    """0: different native glyphs, 1: ambiguous shared origin, 2: known ligature.

    Equal boxes alone never prove a duplicate. A native text object and origin
    shared by two source characters can represent a multi-character glyph.
    Unknown clusters survive with the existing overlap warning. Only a known
    Unicode ligature sequence suppresses that warning.
    """

    def __init__(self, page, chars, *, textpage=None, metadata=None):
        self.page, self.chars = page, chars
        self.textpage = textpage
        self._owns_textpage = textpage is None
        self.cache = {} if metadata is None else dict(metadata)
        self.failed = False

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        if self._owns_textpage and self.textpage is not None:
            self.textpage.close()

    def _metadata(self, index):
        if index in self.cache:
            return self.cache[index]
        if self.failed or len(self.cache) >= MAX_CLUSTER_CHARACTERS:
            return None
        info = None
        try:
            if self.textpage is None:
                self.textpage = self.page.get_textpage()
            obj = raw.FPDFText_GetTextObject(self.textpage.raw, index)
            if obj:
                x, y = ctypes.c_double(), ctypes.c_double()
                if (
                    raw.FPDFText_GetCharOrigin(self.textpage.raw, index, x, y)
                    and math.isfinite(x.value)
                    and math.isfinite(y.value)
                ):
                    info = (ctypes.cast(obj, ctypes.c_void_p).value, x.value, y.value)
        except (AttributeError, PdfiumError):
            self.failed = True
        self.cache[index] = info
        return info

    def __call__(self, first, second):
        if (
            first.index == second.index
            or first.char.isspace()
            or second.char.isspace()
            or max(
                abs(first.x0 - second.x0),
                abs(first.y0 - second.y0),
                abs(first.x1 - second.x1),
                abs(first.y1 - second.y1),
            )
            > 1e-5
        ):
            return 0
        a, b = self._metadata(first.index), self._metadata(second.index)
        if a is None or b is None:
            return 1  # Unavailable metadata must not delete a possible cluster.
        if a[0] != b[0] or max(abs(a[1] - b[1]), abs(a[2] - b[2])) > 1e-7:
            return 0
        start, end = sorted((first.index, second.index))
        if 0 <= start < end < len(self.chars) and end - start <= 2:
            sequence = "".join(self.chars[start : end + 1])
            if sequence in _LIGATURES:
                for index in range(start + 1, end):
                    other = self._metadata(index)
                    if (
                        other is None
                        or other[0] != a[0]
                        or max(abs(other[1] - a[1]), abs(other[2] - a[2])) > 1e-7
                    ):
                        return 1
                return 2
        return 1
