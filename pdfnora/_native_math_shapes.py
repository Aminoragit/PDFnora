# SPDX-License-Identifier: Apache-2.0
"""Bounded ink confirmation of failed native math encoding candidates."""

from __future__ import annotations

import ctypes
import io
from contextlib import closing

from ._engine import pdfium_raw as raw

MAX_RENDERS = 32
MAX_RASTER_WORK = 262144
MAX_TEMPLATE_AXIS = 256
MAX_TEMPLATE_PIXELS = 32768
MIN_INK_IOU = 0.72


class ShapeLimit(Exception):
    """A candidate exhausted the optional shape verification budget."""


def _normalized(image):
    from PIL import Image

    box = image.getbbox()
    if box is None:
        return None
    with closing(image.crop(box)) as cropped:
        with closing(cropped.resize((64, 64), Image.Resampling.BILINEAR)) as sized:
            return sized.tobytes(), cropped.width / cropped.height


class ShapeVerifier:
    """Keep font faces locally; never attach native handles to prepared text."""

    def __init__(self):
        self.fonts = {}
        self.templates = {}
        self.renders = self.raster_work = 0

    def _template(self, key, data, char):
        from PIL import Image, ImageFont

        cache_key = key, char
        if cache_key in self.templates:
            return self.templates[cache_key]
        if key not in self.fonts:
            # Adobe Custom selects the Type 1 program's own Encoding, independent
            # of a PDF dictionary's /Encoding override. Never use Unicode cmap.
            self.fonts[key] = ImageFont.truetype(
                io.BytesIO(data),
                64,
                encoding="ADBC",
                layout_engine=ImageFont.Layout.BASIC,
            )
        font = self.fonts[key]
        left, top, right, bottom = font.getbbox(char)
        width, height = right - left, bottom - top
        if (
            max(width, height) > MAX_TEMPLATE_AXIS
            or width * height > MAX_TEMPLATE_PIXELS
        ):
            raise ShapeLimit
        if width <= 0 or height <= 0:
            self.templates[cache_key] = None
            return None
        mask = font.getmask(char, mode="L")
        width, height = mask.size
        if (
            max(width, height) > MAX_TEMPLATE_AXIS
            or width * height > MAX_TEMPLATE_PIXELS
        ):
            raise ShapeLimit
        with closing(Image.frombytes("L", mask.size, bytes(mask))) as image:
            result = _normalized(image)
        self.templates[cache_key] = result
        return result

    def matches(self, textpage, obj, glyph, key, data):
        from PIL import ImageOps
        from ._native_mapping import _object_ink

        if self.renders >= MAX_RENDERS or self.raster_work >= MAX_RASTER_WORK:
            raise ShapeLimit
        # Rendering an entire text run would not establish this glyph's identity.
        # Restrict to a single BMP character and its UTF-16 terminator, before
        # allocating or rendering anything dependent on untrusted object length.
        if raw.FPDFTextObj_GetText(obj, textpage.raw, None, 0) != 4:
            return False
        text = (ctypes.c_ushort * 2)()
        if raw.FPDFTextObj_GetText(obj, textpage.raw, text, 4) != 4:
            return False
        if text[0] != ord(glyph.char) or text[1] != 0:
            return False
        expected = self._template(key, data, glyph.char)
        if expected is None:
            return False
        self.renders += 1
        page = getattr(textpage, "page", None) or getattr(textpage, "_page", None)
        if page is None:
            return False
        # Tiny strokes otherwise have only a handful of pixels. Improve their
        # sampling without increasing the shared raster allowance or weakening
        # the shape threshold. Ordinary-size operators keep the original scale.
        scale = 12 if glyph.y1 - glyph.y0 < 8 else 3
        ink = _object_ink(page, obj, MAX_RASTER_WORK - self.raster_work, scale)
        if ink is False:
            raise ShapeLimit
        if ink is None:
            return False
        with closing(ink):
            self.raster_work += (ink.width * 2 + 20) * (ink.height * 2 + 20) * 2
            with closing(ImageOps.invert(ink)) as positive:
                actual = _normalized(positive)
        if actual is None or not 0.85 <= actual[1] / expected[1] <= 1.18:
            return False
        intersection = union = 0
        for first, second in zip(actual[0], expected[0]):
            intersection += min(first, second)
            union += max(first, second)
        return bool(union and intersection / union >= MIN_INK_IOU)
