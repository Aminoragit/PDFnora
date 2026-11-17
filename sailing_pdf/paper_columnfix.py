# SPDX-License-Identifier: Apache-2.0
"""PDFium geometry-based, page-local reading order and paragraph grouping.

Adapted from the project owner's Paper ColumnFix implementation. See NOTICE.
Coordinates are visible-page top-left PDF points (1 point = 1/72 inch).
"""
from __future__ import annotations

import codecs
import ctypes
import io
import math
import mmap
import os
import re
import struct
from bisect import bisect_left
from collections import Counter
from dataclasses import dataclass, field, replace
from functools import cached_property
from itertools import islice
from operator import attrgetter, itemgetter
from pathlib import Path
from typing import BinaryIO, Collection, Iterable, Sequence, Union

from . import _engine
from ._engine import pdfium, pdfium_raw

from ._lock import serialized

try:  # Optional native core (_native.c); the Python code below is the reference.
    from . import _native
except ImportError:
    _native = None
if os.environ.get("SAILING_PDF_PURE_PYTHON"):
    _native = None

LAYOUT_VERSION = "paper-columnfix-3-sailing-1"

# A local path, an in-memory PDF, or a readable binary stream.
PdfSource = Union[str, os.PathLike, bytes, bytearray, memoryview, BinaryIO]


@dataclass(frozen=True)
class Box:
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def width(self) -> float:
        return max(0.0, self.x1 - self.x0)

    @property
    def height(self) -> float:
        return max(0.0, self.y1 - self.y0)

    @property
    def center_y(self) -> float:
        return (self.y0 + self.y1) / 2


class _PyGlyph:
    """A visible character: char-array index, text and visible-page box.

    A slotted class with flat coordinates: pages hold tens of thousands of these.
    """

    __slots__ = ("index", "char", "x0", "y0", "x1", "y1", "cy", "upright")

    def __init__(self, index: int, char: str, x0: float, y0: float, x1: float, y1: float,
                 upright: bool = True):
        self.index, self.char = index, char
        self.x0, self.y0, self.x1, self.y1 = x0, y0, x1, y1
        self.cy = (y0 + y1) / 2
        # False for glyphs turned on screen: margin stamps, vertical axis titles.
        self.upright = upright

    @property
    def bbox(self) -> Box:
        return Box(self.x0, self.y0, self.x1, self.y1)


# The native type has the same fields and behaviour and stays out of the cyclic GC.
Glyph = _native.Glyph if _native is not None else _PyGlyph


@dataclass(frozen=True)
class Word:
    text: str
    bbox: Box


@dataclass(frozen=True)
class TextLine:
    text: str
    bbox: Box
    # Glyph runs of each word; excluded from equality (lines compare by text and position).
    _groups: tuple = field(default=(), compare=False, repr=False)
    _word_texts: tuple[str, ...] = field(default=(), compare=False, repr=False)

    @property
    def y(self) -> float:
        return self.bbox.center_y

    @cached_property
    def words(self) -> tuple[Word, ...]:
        # Built on demand: most layout passes only need the line text and box.
        words = tuple(_word(group) for group in self._groups)
        if len(self._word_texts) != len(words):
            return words
        return tuple(Word(text, word.bbox) for text, word in zip(self._word_texts, words))


@dataclass(frozen=True)
class Paragraph:
    text: str
    bbox: Box
    lines: tuple[TextLine, ...] = field(default=(), compare=False, repr=False)


if _native is not None:
    _native.configure(Box, Paragraph)  # classes the native core builds


@dataclass(frozen=True)
class LayoutResult:
    number: int
    kind: str
    split_x: float | None
    confidence: float
    markdown: str
    lines: tuple[TextLine, ...]
    warnings: tuple[str, ...] = ()
    paragraphs: tuple[Paragraph, ...] = ()


@dataclass(frozen=True)
class Settings:
    minimum_column_lines: int = 6
    minimum_line_characters: int = 14
    minimum_line_width_ratio: float = 0.14
    pair_distance: float = 10.0
    pair_fraction: float = 0.35
    line_gap_factor: float = 4.7
    paragraph_gap_factor: float = 0.80
    minimum_confidence: float = 0.48
    max_pages: int = 10_000
    max_pdf_bytes: int = 1024 * 1024 * 1024
    max_chars_per_page: int = 400_000
    max_page_pixels: int = 40_000_000
    max_image_pixels: int = 40_000_000
    max_total_pixels: int = 10_000_000_000
    max_images: int = 100_000
    max_output_chars: int = 64_000_000
    max_json_bytes: int = 256 * 1024 * 1024
    worker_timeout: float | None = None  # seconds for extract(workers=N > 1); None waits
    ocr: str = "auto"  # auto: image-dominated pages with little native text; off / force
    ocr_languages: str = "kor+eng"
    ocr_dpi: int = 300  # capped by scan resolution and max_ocr_pixels
    ocr_psm: int = 0  # 0: choose single-block / automatic layout from ink projections
    ocr_refine: bool = True  # image-grounded word crops, punctuation and spacing
    max_ocr_pixels: int = 8_000_000
    ocr_timeout: float = 30.0
    ocr_min_confidence: float = 60.0
    tesseract_command: str = "auto"  # pip-installed runtime; custom executable is optional
    tessdata_dir: str | None = None
    isolation_timeout: float = 60.0
    isolation_memory_mb: int = 512

    def __post_init__(self) -> None:
        integer_fields = (
            "minimum_column_lines", "minimum_line_characters", "max_pages",
            "max_pdf_bytes", "max_chars_per_page", "max_page_pixels",
            "max_image_pixels", "max_total_pixels", "max_images", "max_output_chars",
            "max_json_bytes",
            "max_ocr_pixels", "isolation_memory_mb",
        )
        for name in integer_fields:
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError("invalid_settings")
        for name in ("minimum_line_width_ratio", "pair_fraction", "minimum_confidence",
                     "pair_distance", "line_gap_factor", "paragraph_gap_factor"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError("invalid_settings")
            if not math.isfinite(value) or value <= 0:
                raise ValueError("invalid_settings")
            if name in ("minimum_line_width_ratio", "pair_fraction", "minimum_confidence") and value > 1:
                raise ValueError("invalid_settings")
        timeout = self.worker_timeout
        if timeout is not None and (isinstance(timeout, bool) or not isinstance(timeout, (int, float))
                                    or not math.isfinite(timeout) or timeout <= 0):
            raise ValueError("invalid_settings")
        if self.ocr not in ("auto", "off", "force"):
            raise ValueError("invalid_settings")
        if (not isinstance(self.ocr_languages, str)
                or not re.fullmatch(r"[A-Za-z0-9_]+(?:\+[A-Za-z0-9_]+)*", self.ocr_languages)
                or len(self.ocr_languages) > 256):
            raise ValueError("invalid_settings")
        if (isinstance(self.ocr_dpi, bool) or not isinstance(self.ocr_dpi, int)
                or not 72 <= self.ocr_dpi <= 300):
            raise ValueError("invalid_settings")
        if type(self.ocr_psm) is not int or self.ocr_psm not in (0, 3, 4, 6, 11, 13):
            raise ValueError("invalid_settings")
        if type(self.ocr_refine) is not bool:
            raise ValueError("invalid_settings")
        for value in (self.ocr_timeout, self.isolation_timeout):
            if (isinstance(value, bool) or not isinstance(value, (int, float))
                    or not math.isfinite(value) or value <= 0):
                raise ValueError("invalid_settings")
        if (isinstance(self.ocr_min_confidence, bool)
                or not isinstance(self.ocr_min_confidence, (int, float))
                or not math.isfinite(self.ocr_min_confidence)
                or not 0 <= self.ocr_min_confidence <= 100):
            raise ValueError("invalid_settings")
        if (not isinstance(self.tesseract_command, str) or not self.tesseract_command
                or "\x00" in self.tesseract_command
                or (self.tessdata_dir is not None
                    and (not isinstance(self.tessdata_dir, str) or "\x00" in self.tessdata_dir))):
            raise ValueError("invalid_settings")


def median(values: Sequence[float]) -> float:
    """``statistics.median`` without its per-call overhead; layout takes many small ones."""
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2


def plain_sum(values: Iterable[float]) -> float:
    """``values[0] + values[1] + ...`` from left to right, the same on every Python version.

    From Python 3.12 on, built-in ``sum()`` adds floats with Neumaier compensation, which
    rounds some totals (coordinate means, for example) differently from 3.10 and 3.11.
    """
    total = 0
    for value in values:
        total += value
    return total


def _as_list(items: Sequence) -> list:
    return items if type(items) is list else list(items)


def union_box(boxes: Sequence[Box]) -> Box:
    return Box(min(b.x0 for b in boxes), min(b.y0 for b in boxes),
               max(b.x1 for b in boxes), max(b.y1 for b in boxes))


Matrix = tuple[float, float, float, float, float, float]


# Viewers fall back to US Letter when no page box is usable.
DEFAULT_PAGE_BOX = (0.0, 0.0, 612.0, 792.0)
MAX_ANNOTATION_OBJECTS = 20_000


def _usable(box) -> bool:
    return (box is not None and all(math.isfinite(v) for v in box)
            and box[2] - box[0] > 0 and box[3] - box[1] > 0)


def page_box(page) -> tuple[float, float, float, float]:
    """Visible area in native space: CropBox within MediaBox, else MediaBox, else Letter.

    A CropBox outside the MediaBox leaves PDFium an empty page box although the
    page has text; viewers then show the MediaBox.
    """
    box = page.get_bbox()
    if _usable(box):
        return tuple(box)
    try:
        media = page.get_mediabox()
    except Exception:
        media = None
    return tuple(media) if _usable(media) else DEFAULT_PAGE_BOX


def page_size(page) -> tuple[float, float]:
    """Visible width and height in points, after /Rotate."""
    left, bottom, right, top = page_box(page)
    width, height = right - left, top - bottom
    return (height, width) if page.get_rotation() in (90, 270) else (width, height)


def visible_matrix(page) -> Matrix:
    """Affine ``(a, b, c, d, e, f)`` from native page space to visible top-left points.

    A point maps as ``(a*x + c*y + e, b*x + d*y + f)``; CropBox origin and /Rotate
    are applied, so results match what a viewer shows.
    """
    left, bottom, right, top = page_box(page)
    rotation = page.get_rotation()
    if rotation == 90:
        return (0.0, 1.0, 1.0, 0.0, -bottom, -left)
    if rotation == 180:
        return (-1.0, 0.0, 0.0, 1.0, right, -bottom)
    if rotation == 270:
        return (0.0, -1.0, -1.0, 0.0, top, right)
    return (1.0, 0.0, 0.0, -1.0, -left, top)


def multiply(first: Matrix, second: Matrix) -> Matrix:
    """Apply ``first``, then ``second``."""
    a1, b1, c1, d1, e1, f1 = first
    a2, b2, c2, d2, e2, f2 = second
    return (a1 * a2 + b1 * c2, a1 * b2 + b1 * d2, c1 * a2 + d1 * c2, c1 * b2 + d1 * d2,
            e1 * a2 + f1 * c2 + e2, e1 * b2 + f1 * d2 + f2)


def apply_rect(matrix: Matrix, rect: Sequence[float]) -> tuple[float, float, float, float]:
    """Bounding box ``(x0, y0, x1, y1)`` of a transformed ``(left, bottom, right, top)``."""
    a, b, c, d, e, f = matrix
    left, bottom, right, top = rect
    xs = (a * left + c * bottom + e, a * left + c * top + e,
          a * right + c * bottom + e, a * right + c * top + e)
    ys = (b * left + d * bottom + f, b * left + d * top + f,
          b * right + d * bottom + f, b * right + d * top + f)
    return min(xs), min(ys), max(xs), max(ys)


def pdf_box(page, rect: Sequence[float]) -> Box:
    """Native bottom-left coordinates to the rotated, visible page's top-left."""
    return Box(*apply_rect(visible_matrix(page), rect))


MAX_EXPORT_OBJECTS = 100_000  # Includes skipped text/paths, Forms and null handles.
MAX_EXPORT_DEPTH = 15


class _ObjectTraversalLimit(Exception):
    pass


def page_objects(page, types: Sequence[int]):
    """Yield ``(object, matrix)`` for page objects of ``types``, Form XObjects included.

    ``matrix`` maps the coordinates PDFium reports for the object (its bounds, or
    the parent space of its own matrix) to native page space, or is None at the
    top level. PDFium reports nested objects in their form's own space. All
    objects share a count budget, including types skipped by the filter; depth
    exhaustion is reported rather than silently omitting deeper images.
    """
    wanted = set(types)
    remaining = MAX_EXPORT_OBJECTS

    def walk(container=None, level=0, parent=None):
        nonlocal remaining
        handle = container.raw if container is not None else page.raw
        count = (pdfium_raw.FPDFFormObj_CountObjects(handle) if container is not None
                 else pdfium_raw.FPDFPage_CountObjects(handle))
        if count < 0:
            raise pdfium.PdfiumError("Failed to get number of pageobjects.")
        if count > remaining:
            raise _ObjectTraversalLimit
        remaining -= count  # Reserve children before fetching or wrapping any.
        getter = (pdfium_raw.FPDFFormObj_GetObject if container is not None
                  else pdfium_raw.FPDFPage_GetObject)
        for index in range(count):
            raw_obj = getter(handle, index)
            if not raw_obj:
                raise pdfium.PdfiumError("Failed to get pageobject.")
            kind = pdfium_raw.FPDFPageObj_GetType(raw_obj)
            is_form = kind == pdfium_raw.FPDF_PAGEOBJ_FORM
            if kind not in wanted and not is_form:
                continue  # No wrapper for text/paths skipped during image export.
            obj = pdfium.PdfObject(raw_obj, page=page, container=container, level=level)
            if kind in wanted:
                yield obj, parent
            if is_form:
                if level >= MAX_EXPORT_DEPTH - 1:
                    raise _ObjectTraversalLimit
                matrix = obj.get_matrix().get()
                nested = multiply(matrix, parent) if parent is not None else matrix
                if not all(math.isfinite(value) for value in nested):
                    raise pdfium.PdfiumError("Invalid Form transformation.")
                yield from walk(obj, level + 1, nested)

    yield from walk()


_NOT_TEXT = frozenset("\x00\ufeff\ufffd")
_SPACES = frozenset(" \t\u00a0")
_TRAILING_PUNCTUATION = frozenset(",.!?;:%)]}")
_VISIBLE: dict[str, bool] = {}  # Per character: printable and not white space.
UPRIGHT_DEGREES = 15.0  # Glyphs turned further than this are not part of horizontal lines.


# PDFium keeps one wchar_t per char index. Where that is UTF-16 (Windows), a page's
# codes, surrogate halves included, come back from one call that matches the
# per-index API exactly; elsewhere each index is read on its own.
_BULK_CODES = ctypes.sizeof(ctypes.c_wchar) == 2


def _char_codes(handle, count: int) -> list[int]:
    if _BULK_CODES and count:
        buffer = (ctypes.c_ushort * (count + 1))()
        if pdfium_raw.FPDFText_GetText(handle, 0, count, buffer) == count + 1:
            return buffer[:count]
    get_unicode = pdfium_raw.FPDFText_GetUnicode
    return [get_unicode(handle, i) for i in range(count)]


_FIRST = itemgetter(0)
_RECT = struct.Struct("4f")  # FS_RECTF: left, top, right, bottom
_UNTYPED: dict[str, tuple] = {}
# Only real ctypes functions may reach ctypes.cast: on Python 3.10 casting a Mock recurses
# through its _as_parameter_ attributes in C until the stack overflows.
_CFUNCTION = ctypes._CFuncPtr


def _untyped(name: str, restype):
    """PDFium function ``name`` and the handle form it takes, without argument checks.

    Per-character loops pass plain ints and ready ctypes objects, so a copy of the
    function without ``argtypes`` makes each call about 40% cheaper. Callables that
    are not ctypes functions (test doubles) are returned as they are, with None.
    """
    function = getattr(pdfium_raw, name)
    cached = _UNTYPED.get(name)
    if cached is None or cached[0] is not function:
        untyped = None
        if isinstance(function, _CFUNCTION):
            untyped = type(function)(ctypes.cast(function, ctypes.c_void_p).value)
            untyped.argtypes, untyped.restype = None, restype
        cached = _UNTYPED[name] = (function, untyped)
    return cached[1] or cached[0], cached[1] is not None


_NATIVE_FUNCTIONS = ("FPDFText_GetText", "FPDFText_GetUnicode", "FPDFText_GetLooseCharBox",
                     "FPDFText_GetCharAngle")
_NATIVE_ADDRESSES: dict[tuple[str, ...], tuple] = {}


def _native_addresses(names: tuple[str, ...] = _NATIVE_FUNCTIONS) -> tuple | None:
    """Addresses of the PDFium functions a native loop calls; None for test doubles.

    32-bit Windows is left to the Python loop: PDFium's calling convention there
    is not the C default the native loop assumes.
    """
    if os.name == "nt" and ctypes.sizeof(ctypes.c_void_p) == 4:
        return None
    functions = tuple(getattr(pdfium_raw, name) for name in names)
    cached = _NATIVE_ADDRESSES.get(names)
    if cached is None or any(x is not y for x, y in zip(cached[0], functions)):
        addresses = (tuple(ctypes.cast(f, ctypes.c_void_p).value for f in functions)
                     if all(isinstance(f, _CFUNCTION) for f in functions) else None)
        cached = _NATIVE_ADDRESSES[names] = (functions, addresses)
    return cached[1]


def _characters(page, settings: Settings) -> tuple[list[Glyph], list[str]]:
    textpage = page.get_textpage()
    try:
        count = textpage.count_chars()
        if count > settings.max_chars_per_page:
            raise ValueError("char_limit_exceeded")
        handle = textpage.raw
        rotation = page.get_rotation()
        width, height = page_size(page)
        # Bound absurd glyph boxes by the page's longer side: on short pages (labels,
        # banners) ordinary text is taller than a fifth of the page height. Tiny pages
        # still accept glyphs up to an inch tall.
        longer = max(width, height)
        max_width, max_height = max(longer * 0.40, 144.0), max(longer * 0.20, 72.0)
        # The visible matrix only swaps or flips axes, so two corners bound a box.
        a, b, c, d, e, f = visible_matrix(page)
        plain = (a, b, c, d) == (1.0, 0.0, 0.0, -1.0)  # No /Rotate: shift and flip y.
        addresses = _native_addresses() if _native is not None else None
        if addresses is not None:
            glyphs, chars = _native.characters(ctypes.cast(handle, ctypes.c_void_p).value, count,
                                      *addresses, (a, b, c, d, e, f), plain, width, height,
                                      max_width, max_height, _BULK_CODES, rotation)
            from ._native_hyphens import restore
            glyphs, chars = restore(handle, glyphs, chars, (a, b, c, d, e, f), rotation,
                                    max_width, max_height)
            from ._native_text_clusters import prepare
            from ._native_math_encoding import restore as restore_math
            return restore_math(textpage, prepare(textpage, *_visible_glyphs(glyphs, chars, width, height)))
        codes = _char_codes(handle, count)
        chars = [""] * count
        glyphs: list[Glyph] = []
        get_box, fast = _untyped("FPDFText_GetLooseCharBox", ctypes.c_int)
        box_handle, rect = ((ctypes.cast(handle, ctypes.c_void_p), (ctypes.c_float * 4)()) if fast
                            else (handle, pdfium_raw.FS_RECTF()))
        read_rect = _RECT.unpack_from
        isfinite = math.isfinite
        visible_chars = _VISIBLE
        last = None  # The previous kept glyph.
        turned: list[int] = []  # Glyphs whose angle may matter, by list position.
        index = 0
        while index < count:
            code = codes[index]
            start = index
            index += 1
            if not 0 < code < 0xD800:
                if (0xD800 <= code <= 0xDBFF and index < count
                        and 0xDC00 <= codes[index] <= 0xDFFF):
                    code = 0x10000 + ((code - 0xD800) << 10) + codes[index] - 0xDC00
                    index += 1
                if not 0 < code <= 0x10FFFF or 0xD800 <= code <= 0xDFFF:
                    continue
            char = chr(code)
            chars[start] = char
            visible = visible_chars.get(char)
            if visible is None:
                visible = visible_chars[char] = not (char.isspace() or char in _NOT_TEXT
                                                     or not char.isprintable())
            if not visible:
                continue
            if not get_box(box_handle, start, rect):
                continue
            left, top, right, bottom = read_rect(rect)
            # Float32 inputs cannot overflow a double sum: finite iff all four are.
            if not isfinite(left + bottom + right + top):
                continue
            if plain:
                xa, xb, ya, yb = left + e, right + e, f - bottom, f - top
            else:
                xa, xb = a * left + c * bottom + e, a * right + c * top + e
                ya, yb = b * left + d * bottom + f, b * right + d * top + f
            if xa <= xb:
                x0, x1 = xa, xb
            else:
                x0, x1 = xb, xa
            if ya <= yb:
                y0, y1 = ya, yb
            else:
                y0, y1 = yb, ya
            if not (0 < x1 - x0 <= max_width and 0 < y1 - y0 <= max_height):
                continue
            if x1 < 0 or y1 < 0 or x0 > width or y0 > height:
                continue
            # A turn is possible for boxes that are not clearly taller than wide, or
            # after a step from the previous glyph that is not level (tilted runs,
            # vertical text, line ends). A level step rightwards from the glyph just
            # before keeps a glyph upright whatever its angle (see _level_neighbour),
            # so almost all text, CJK included, needs no angle from PDFium.
            cy = (y0 + y1) / 2
            ask = x1 - x0 >= 0.7 * (y1 - y0)
            if last is not None:
                if not ask:
                    ask = (abs(cy - last.cy)
                           > 0.15 * abs((x0 + x1) / 2 - (last.x0 + last.x1) / 2) + 0.1)
                if ask and start - last.index <= 2:
                    dx = (x0 + x1 - last.x0 - last.x1) / 2
                    ask = not (dx > 0 and abs(cy - last.cy) <= 0.15 * dx + 0.1)
            if ask:
                turned.append(len(glyphs))
            last = Glyph(start, char, x0, y0, x1, y1)
            glyphs.append(last)
        if turned:
            get_angle, fast = _untyped("FPDFText_GetCharAngle", ctypes.c_float)
            angle_handle = ctypes.cast(handle, ctypes.c_void_p) if fast else handle
            for position in turned:
                glyph = glyphs[position]
                if _level_neighbour(glyphs, position):
                    continue
                # The visible angle adds /Rotate to PDFium's page-space angle (-1: unknown).
                angle = get_angle(angle_handle, glyph.index)
                if angle >= 0:
                    visible_angle = (math.degrees(angle) + rotation) % 360
                    glyph.upright = (visible_angle <= UPRIGHT_DEGREES
                                     or visible_angle >= 360 - UPRIGHT_DEGREES)
        from ._native_hyphens import restore
        glyphs, chars = restore(handle, glyphs, chars, (a, b, c, d, e, f), rotation,
                                max_width, max_height)
        from ._native_text_clusters import prepare
        from ._native_math_encoding import restore as restore_math
        return restore_math(textpage, prepare(textpage, *_visible_glyphs(glyphs, chars, width, height)))
    finally:
        textpage.close()


def _visible_glyphs(glyphs, chars, width, height):
    """Keep visible bounds and collapse alternate spellings of one PDF glyph.

    Quartz exports sometimes map one character to hyphen, soft hyphen and
    U+2010. Collapse only neighboring aliases with indistinguishable rectangles;
    distinct punctuation, mathematical minus signs and repeated dashes survive.
    """
    kept = None
    previous = None
    for position, glyph in enumerate(glyphs):
        if (previous is not None and glyph.char in '-\u2010' and previous.char in '-\u2010'
                and glyph.char != previous.char and 0 < glyph.index - previous.index <= 3
                and max(abs(glyph.x0 - previous.x0), abs(glyph.y0 - previous.y0),
                        abs(glyph.x1 - previous.x1), abs(glyph.y1 - previous.y1)) <= 1e-5):
            if kept is None:
                kept = glyphs[:position]
            chars[glyph.index] = ''
            continue
        previous = glyph
        if glyph.x0 < 0 or glyph.y0 < 0 or glyph.x1 > width or glyph.y1 > height:
            # Old scan text layers can extend beyond the crop box. Keep the
            # visible part, with the same source index and text in both cores.
            if kept is None:
                kept = glyphs[:position]
            x0, y0 = max(0.0, glyph.x0), max(0.0, glyph.y0)
            x1, y1 = min(width, glyph.x1), min(height, glyph.y1)
            if x1 <= x0 or y1 <= y0:
                continue
            glyph = Glyph(glyph.index, glyph.char, x0, y0, x1, y1, glyph.upright)
        if kept is not None:
            kept.append(glyph)
    return (glyphs if kept is None else kept), chars


def _level_step(first: Glyph, second: Glyph) -> bool:
    """Whether ``second`` follows ``first`` rightwards on the same horizontal baseline."""
    dx = (second.x0 + second.x1 - first.x0 - first.x1) / 2
    return dx > 0 and abs(second.cy - first.cy) <= 0.15 * dx + 0.1


def _level_neighbour(glyphs: Sequence[Glyph], position: int) -> bool:
    """Whether a glyph steps level and rightwards to or from a neighbour in its run.

    Such a glyph is upright whatever its own angle: a turned glyph on a level,
    left-to-right run is styling, not rotated text. Some producers draw italics by
    turning each glyph (HWP turns them by about 20 degrees) while the run stays on
    one horizontal baseline; that text belongs to the horizontal flow. Margin
    stamps, tilted stamps and vertical axis titles advance off the horizontal and
    stay rotated.
    """
    glyph = glyphs[position]
    for k in (position - 1, position + 1):
        if 0 <= k < len(glyphs):
            other = glyphs[k]
            if abs(other.index - glyph.index) <= 2 and (
                    _level_step(other, glyph) if other.index < glyph.index
                    else _level_step(glyph, other)):
                return True
    return False


def _word(group: Sequence[Glyph]) -> Word:
    return Word("".join(g.char for g in group),
                Box(min(g.x0 for g in group), min(g.y0 for g in group),
                    max(g.x1 for g in group), max(g.y1 for g in group)))


def _word_groups(glyphs: Sequence[Glyph], raw: Sequence[str]) -> list[list[Glyph]]:
    """Split one left-to-right run of glyphs at spaces and wide gaps."""
    if not glyphs:
        return []
    if _native is not None:
        return _native.word_groups(_as_list(glyphs), _as_list(raw))
    widths = [g.x1 - g.x0 for g in glyphs if g.x1 > g.x0]
    threshold = max(2.8, (median(widths) if widths else 5.0) * 0.85)
    previous = glyphs[0]
    group = [previous]
    groups = [group]
    trailing, spaces = _TRAILING_PUNCTUATION, _SPACES
    for current in islice(glyphs, 1, None):
        if current.char not in trailing and (
                current.x0 - previous.x1 >= threshold
                or (1 < current.index - previous.index <= 6
                    and not spaces.isdisjoint(raw[previous.index + 1:current.index]))):
            group = [current]
            groups.append(group)
        else:
            group.append(current)
        previous = current
    return groups


_CY, _X0 = attrgetter("cy"), attrgetter("x0")
_BY_X = attrgetter("x0", "index")


def _text_rows(glyphs: Sequence[Glyph]) -> list[list[Glyph]]:
    """Glyphs grouped into visual rows, top to bottom, each ordered left to right."""
    if _native is not None:
        return _native.text_rows(_as_list(glyphs))
    heights = [g.y1 - g.y0 for g in glyphs if g.y1 - g.y0 >= 2]
    if not heights:
        heights = [g.y1 - g.y0 for g in glyphs if g.y1 > g.y0]
    typical = median(heights) if heights else 9.0
    row_tolerance = max(0.1, min(1.8, typical * .5), min(4.5, typical * .38))
    rows: list[list[Glyph]] = []
    row: list[Glyph] = []
    mean, count = 0.0, 0  # Running mean y of the current row.
    # Two stable sorts order by (cy, x0) without building a key tuple per glyph.
    ordered = sorted(glyphs, key=_X0)
    ordered.sort(key=_CY)
    for glyph in ordered:
        center = glyph.cy
        if row and abs(center - mean) <= row_tolerance:
            row.append(glyph)
            mean = (mean * count + center) / (count + 1)
            count += 1
        else:
            row = [glyph]
            rows.append(row)
            mean, count = center, 1
    for row in rows:
        row.sort(key=_BY_X)
    return rows


def text_block(glyphs: Sequence[Glyph], raw: Sequence[str]) -> str:
    """Plain text of a small region such as a table cell: one line per visual row."""
    return "\n".join(" ".join("".join(g.char for g in group) for group in _word_groups(row, raw))
                     for row in _text_rows(glyphs))


# Lines share a visual row when their centres differ by at most 0.5 pt and by at most 0.15
# of the smaller line height. Fragments of one text row differ there by font metrics or
# float noise; consecutive lines of a paragraph and raised scripts sit much further apart,
# and boxes staggered by more (map labels, chart ticks) keep their top-to-bottom order.
# Corpus distributions: docs/row-order-fix-2026-11-11.md.
_ROW_SHARE, _ROW_CAP = 0.15, 0.5
_LINE_X0 = attrgetter("bbox.x0")


def _row_ends(ordered: Sequence[TextLine]) -> list[int]:
    """End positions of the visual rows in ``ordered``, lines sorted by (y, x0).

    A row starts at a line and takes the lines after it whose centre lies within the
    row limit of that first line's centre, so it never reaches further than the limit.
    """
    ends = []
    start, count = 0, len(ordered)
    while start < count:
        first = ordered[start]
        top, height = first.y, first.bbox.height
        end = start + 1
        while end < count:
            line = ordered[end]
            if line.y - top > min(_ROW_CAP, _ROW_SHARE * min(height, line.bbox.height)):
                break
            end += 1
        ends.append(end)
        start = end
    return ends


def _row_keys(row: list[tuple]) -> list[tuple]:
    """Entries ``((y, x0), line)`` of one text row, left to right, each keyed by the
    first line of its visual row instead, so the lines of a visual row sort together."""
    order = sorted(range(len(row)), key=lambda k: row[k][0])
    keyed, start = row[:], 0
    for end in _row_ends([row[k][1] for k in order]):
        key = row[order[start]][0]
        for k in order[start + 1:end]:
            keyed[k] = (key, row[k][1])
        start = end
    return keyed


def _left_to_right(ordered: list[TextLine]) -> list[TextLine]:
    """``ordered`` (lines sorted by (y, x0)) with each visual row read left to right."""
    ends = _row_ends(ordered)
    if len(ends) == len(ordered):
        return ordered
    result, start = [], 0
    for end in ends:
        result.extend(sorted(ordered[start:end], key=_LINE_X0) if end - start > 1
                      else ordered[start:end])
        start = end
    return result


def _get_lines(glyphs: Sequence[Glyph], raw: Sequence[str], settings: Settings,
               column_split: float | None = None, maximum_gap: float | None = None,
               rows: Sequence[Sequence[Glyph]] | None = None,
               memo: dict | None = None,
               column_splits: Sequence[float] = (), gutter_gap: float = 15.0) -> list[TextLine]:
    """Lines: visual rows split at wide gaps (and at known column gutters).

    Lines come top to bottom by centre, the lines of one text row that share a visual
    row (see _row_ends) together and left to right. ``rows`` from :func:`_text_rows`
    and a ``memo`` dict may be passed to reuse rows, row gaps and finished lines across
    passes over the same glyphs.
    """
    memo = {} if memo is None else memo
    # Fragment keys use source indices. Replacement glyphs/raw arrays can keep
    # those indices while changing text, word boundaries or coordinates. Hold
    # the objects themselves so allocator id reuse cannot alias an old input.
    identity = rows if rows is not None else glyphs
    previous = memo.get("input_identity")
    if (previous is None or previous[0] is not identity or previous[1] is not raw
            or previous[2] != settings.line_gap_factor):
        memo.clear()
        memo["input_identity"] = (identity, raw, settings.line_gap_factor)
    if not glyphs:
        return []
    splits = (column_split,) if column_split is not None else tuple(column_splits)
    if _native is not None:
        return _native.lines(_as_list(rows) if rows is not None else _text_rows(glyphs),
                             _as_list(raw), settings.line_gap_factor, maximum_gap, splits,
                             gutter_gap, memo, Box, TextLine)
    shapes = memo.setdefault("rows", {})
    entries: list[tuple] = []  # ((y, x0), line)
    for ordered in rows if rows is not None else _text_rows(glyphs):
        # Gaps and the split width of a row do not change between passes.
        row_key = (ordered[0].index, ordered[-1].index, len(ordered))
        shape = shapes.get(row_key)
        if shape is None:
            gaps = [glyph.x0 - previous.x1 for previous, glyph in zip(ordered, islice(ordered, 1, None))]
            unit = median([g.x1 - g.x0 for g in ordered])
            shape = shapes[row_key] = (max(20.0, settings.line_gap_factor * unit), gaps,
                                       max(gaps, default=-math.inf))
        split_gap, gaps, widest = shape
        if maximum_gap is not None:
            split_gap = min(split_gap, maximum_gap)
        if widest <= split_gap and (widest < gutter_gap or not splits):
            fragments: Sequence[Sequence[Glyph]] = (ordered,)  # Most rows: one line.
        else:
            fragments = [[ordered[0]]]
            for position, gap in enumerate(gaps, 1):
                glyph = ordered[position]
                if gap > split_gap or (gap >= gutter_gap and any(
                        ordered[position - 1].x1 <= split + 10 and glyph.x0 >= split + 4
                        for split in splits)):
                    fragments.append([glyph])
                else:
                    fragments[-1].append(glyph)
        start = len(entries)
        for fragment in fragments:
            # A contiguous slice of an x-ordered row is identified by its ends and length.
            key = (fragment[0].index, fragment[-1].index, len(fragment))
            entry = memo.get(key)
            if entry is None:
                groups = tuple(_word_groups(fragment, raw))
                line = TextLine(" ".join(["".join([g.char for g in group]) for group in groups]),
                                Box(fragment[0].x0, min([g.y0 for g in fragment]),
                                    max([g.x1 for g in fragment]), max([g.y1 for g in fragment])),
                                groups)
                entry = memo[key] = ((line.y, line.bbox.x0), line)
            entries.append(entry)
        if len(entries) - start > 1:
            # A centre a hair lower must not put the right part of a visual row first.
            entries[start:] = _row_keys(entries[start:])
    entries.sort(key=_FIRST)
    return [line for _order, line in entries]


def _has_neighbor(ordered: Sequence[float], value: float, distance: float) -> bool:
    """Whether a sorted sequence holds a value within ``distance`` (nearest neighbours only)."""
    position = bisect_left(ordered, value)
    return any(abs(value - ordered[k]) <= distance
               for k in (position - 1, position) if 0 <= k < len(ordered))


def _column_split(lines: Sequence[TextLine], page_width: float,
                  settings: Settings, require_alignment: bool = False) -> tuple[float | None, float]:
    if _native is not None:
        return _native.column_split(lines, page_width, settings.minimum_line_characters,
                                    settings.minimum_line_width_ratio,
                                    settings.minimum_column_lines, settings.pair_distance,
                                    settings.pair_fraction, settings.minimum_confidence,
                                    require_alignment)
    eligible = [line for line in lines
                if len(line.text.strip()) >= settings.minimum_line_characters
                and line.bbox.width >= page_width * settings.minimum_line_width_ratio]
    if len(eligible) < settings.minimum_column_lines * 2:
        return None, 0.0
    best_split = None
    best_score = float("-inf")
    best_confidence = 0.0
    splits = [page_width * (0.35 + 0.30 * step / 23.0) for step in range(24)]
    ordered = sorted(eligible, key=lambda line: (line.y, line.bbox.x0))
    gutters = [(a.bbox.x1 + b.bbox.x0) / 2 for a, b in zip(ordered, ordered[1:])
               if abs(a.y - b.y) <= settings.pair_distance
               and b.bbox.x0 - a.bbox.x1 >= 12
               and page_width * 0.35 <= (a.bbox.x1 + b.bbox.x0) / 2 <= page_width * 0.65]
    if gutters:
        splits.append(median(gutters))
    for split in splits:
        margin = max(6.0, page_width * 0.008)
        left = [line for line in eligible if line.bbox.x1 <= split - margin]
        right = [line for line in eligible if line.bbox.x0 >= split + margin]
        crossing = [line for line in eligible
                    if line.bbox.x0 < split - margin and line.bbox.x1 > split + margin]
        count = min(len(left), len(right))
        if count < settings.minimum_column_lines:
            continue
        if require_alignment:
            tolerance = max(12.0, page_width * 0.02)
            starts = [median([line.bbox.x0 for line in column]) for column in (left, right)]
            if any(sum(abs(line.bbox.x0 - start) <= tolerance for line in column)
                   / len(column) < 0.75 for column, start in zip((left, right), starts)):
                continue
        right_ys = sorted(line.y for line in right)
        paired = sum(_has_neighbor(right_ys, line.y, settings.pair_distance) for line in left)
        ratio = paired / count
        if ratio < settings.pair_fraction:
            continue
        coverage = count / max(1, len(eligible) / 2)
        crosses = len(crossing) / len(eligible)
        confidence = min(1.0, 0.35 * min(1.0, coverage) + 0.55 * min(1.0, ratio)
                         + 0.10 * (1.0 - crosses))
        score = count * 0.8 + paired * 1.3 - len(crossing) * 1.1
        gutter_center = (max(line.bbox.x1 for line in left)
                         + min(line.bbox.x0 for line in right)) / 2
        score -= abs(split - gutter_center) * 0.01
        if score > best_score:
            best_score, best_split, best_confidence = score, split, confidence
    if best_split is None or best_confidence < settings.minimum_confidence:
        return None, best_confidence
    return best_split, best_confidence


def _type_size(line: TextLine) -> float:
    """The line's typical glyph height; superscripts and symbols barely move a median."""
    if _native is not None:
        return _native.type_size(line._groups, line.bbox.height)
    heights = [g.y1 - g.y0 for group in line._groups for g in group]
    return median(heights) if heights else max(1.0, line.bbox.height)


def paragraph_blocks(lines: Sequence[TextLine], settings: Settings) -> list[Paragraph]:
    if not lines:
        return []
    if _native is not None:
        return _native.paragraph_blocks(lines, settings.paragraph_gap_factor)
    # Top to bottom; lines of one visual row (as _get_lines keeps them) left to right.
    ordered = _left_to_right(sorted(lines, key=lambda line: (line.y, line.bbox.x0)))
    normal_gap = max(3.0, median([max(2.0, line.bbox.height) for line in ordered])
                     * settings.paragraph_gap_factor)
    sizes = {id(line): _type_size(line) for line in ordered}
    groups: list[list[TextLine]] = [[ordered[0]]]
    for line in ordered[1:]:
        last = groups[-1][-1]
        heading = bool(re.match(r"^\d+(?:\.\d+)*\.?\s+[A-Z]", line.text))
        # A change of type size separates headings, captions and footnotes from body text;
        # very short lines (list numbers, note marks) are no evidence either way.
        size, last_size = sizes[id(line)], sizes[id(last)]
        resized = (len(line.text) > 3 and len(last.text) > 3
                   and abs(size - last_size) > 0.25 * min(size, last_size))
        if line.bbox.y0 - last.bbox.y1 > normal_gap or heading or resized:
            groups.append([])
        groups[-1].append(line)
    paragraphs = []
    for group in groups:
        text = group[0].text
        for line in group[1:]:
            text += ("" if text.endswith("-") and line.text[:1].islower() else " ") + line.text
        paragraphs.append(Paragraph(text, union_box([line.bbox for line in group]), tuple(group)))
    return paragraphs


def _same_row(a: TextLine, b: TextLine) -> bool:
    return abs(a.y - b.y) <= 0.5 * min(a.bbox.height, b.bbox.height)


def _two_column_blocks(lines: Sequence[TextLine], split: float,
                       settings: Settings, segment=None) -> list[Paragraph]:
    """Read each band left column, right column, then the full-width row below it.

    Every line lands in exactly one band or row. A line level with a full-width
    row (a side label, a third fragment) is read with that row, left to right.
    ``segment(column_lines)`` may return a column's paragraphs (None: one column).
    """
    rows: list[list[TextLine]] = []
    for line in sorted((line for line in lines
                        if line.bbox.x0 < split - 4 and line.bbox.x1 > split + 4),
                       key=lambda line: (line.y, line.bbox.x0)):
        if rows and _same_row(rows[-1][0], line):
            rows[-1].append(line)
        else:
            rows.append([line])
    separators = {id(line) for row in rows for line in row}
    bands: list[list[TextLine]] = [[] for _ in range(len(rows) + 1)]
    for line in lines:
        if id(line) in separators:
            continue
        for number, row in enumerate(rows):
            if _same_row(row[0], line):
                row.append(line)
                break
            if line.y < row[0].y:
                bands[number].append(line)
                break
        else:
            bands[-1].append(line)
    output: list[Paragraph] = []
    for number, band in enumerate(bands):
        left = [line for line in band if line.bbox.x1 <= split]
        right = [line for line in band if line.bbox.x0 >= split]
        ambiguous = [line for line in band if line.bbox.x0 < split < line.bbox.x1]
        for column in (left, right, ambiguous):
            paragraphs = (segment(column) if segment is not None and column is not ambiguous
                          and len(column) > 1 else None)
            output.extend(paragraph_blocks(column, settings) if paragraphs is None else paragraphs)
        if number < len(rows):
            output.extend(Paragraph(line.text, line.bbox, (line,))
                          for line in sorted(rows[number], key=lambda line: line.bbox.x0))
    return output


def _gutter_columns(glyphs: Sequence[Glyph], chars: Sequence[str], settings: Settings,
                    rows: Sequence, memo: dict, lines: Sequence[TextLine], split: float,
                    page_width: float) -> tuple | None:
    """``(lines, paragraphs)`` of a two-column page whose sides hold columns of their own.

    A side can hold two prose columns (a three-column spread split between its second
    and third column) or a prose column beside a sparse sidebar; then that side is
    read column by column too. Gutters come from glyph rows (a 12 pt gutter is inside
    one line otherwise); rows are re-cut there, and the side is cut where the line
    boxes leave a gap that ``_native_regions.column_evidence`` accepts. None (keep the
    two-column reading) when no side has such a gutter.
    """
    from ._native_regions import channels, column_evidence, column_possible, cut, reline
    work: dict = {}
    factor = settings.line_gap_factor
    found = [*channels(rows, hi=split, line_gap_factor=factor, work=work),
             *channels(rows, lo=split, line_gap_factor=factor, work=work)]
    if not found:
        return None
    candidate = reline(lines, found, chars, settings)
    accepted = []

    def accept(left, right, _gap):
        return column_evidence(left, right, settings, page_width)

    body: dict = {}  # per-line body test, shared by every cut of this page

    def segment(column):
        groups = cut(column, accept,
                     possible=lambda region: column_possible(region, settings, page_width, body))
        if groups is None:
            return None
        accepted.append(len(groups))
        return [paragraph for group in groups for paragraph in paragraph_blocks(group, settings)]

    blocks = _two_column_blocks(candidate, split, settings, segment)
    return (candidate, blocks) if accepted else None


def _numeric_panels(chars, settings, rows, lines):
    from ._native_regions import channels, cut, has_numeric_axis, panel_evidence, panel_possible, reline
    if not has_numeric_axis(lines):
        return None
    found = channels(rows, line_gap_factor=settings.line_gap_factor)
    if not found:
        return None
    candidate = reline(lines, found, chars, settings)
    cache = {}  # per-line text tests, shared by every cut of this page
    groups = cut(candidate, lambda left, right, gap: panel_evidence(left, right, gap, cache=cache),
                 headings=True, possible=lambda region: panel_possible(region, cache))
    if groups is None:
        return None
    return candidate, [p for group in groups for p in paragraph_blocks(group, settings)]


def _reads_left_to_right(glyphs: Sequence[Glyph]) -> bool:
    """Whether consecutive characters mostly advance left to right on the visible page.

    A /Rotate page whose text is upright on screen qualifies; sideways text,
    vertical CJK and right-to-left scripts do not, and keep PDFium's content order.
    """
    if _native is not None:
        return _native.reads_left_to_right(_as_list(glyphs))
    forward = other = 0
    if not glyphs:
        return True
    first = glyphs[0]
    last_index, last_x0, last_x1, last_cy = first.index, first.x0, first.x1, first.cy
    for current in islice(glyphs, 1, None):
        index, x0, x1, cy = current.index, current.x0, current.x1, current.cy
        if index == last_index + 1:
            dx = (x0 + x1 - last_x0 - last_x1) / 2
            dy = cy - last_cy
            if abs(dx) + abs(dy) >= 0.5:
                if dx > 0 and abs(dy) <= 0.5 * dx:
                    forward += 1
                elif not (dy > current.y1 - current.y0 and dx < -(x1 - x0)):
                    other += 1  # Not a wrap to the start of the next line either.
        last_index, last_x0, last_x1, last_cy = index, x0, x1, cy
    return forward >= 0.6 * (forward + other)


def _content_order(page, number: int, settings: Settings, prepared=None, *, use_glyph_text=False) -> LayoutResult:
    text = ''
    if not use_glyph_text:
        textpage = page.get_textpage()
        try:
            if textpage.count_chars() > settings.max_chars_per_page:
                raise ValueError("char_limit_exceeded")
            text = textpage.get_text_bounded().replace("\r\n", "\n")
        finally:
            textpage.close()
    # Same characters as the layout path: no control codes or private-use icons.
    text = "".join(char for char in text if char in "\n\t" or char.isprintable()).strip()
    # Preserve detached lines as well as the fallback string. OCR composition
    # and word extraction still need these native glyphs on mixed raster pages.
    glyphs, chars = prepared if prepared is not None else _characters(page, settings)
    blocks = _side_paragraphs(glyphs, chars)
    if use_glyph_text:
        text = '\n\n'.join(block.text for block in blocks)
    lines = tuple(line for block in blocks for line in block.lines)
    if page.get_rotation():
        return LayoutResult(number, "unsupported_rotation", None, 0.0, text, lines,
                            ("rotation_not_supported",), blocks)
    return LayoutResult(number, "unsupported_text_direction", None, 0.0, text, lines,
                        ("text_direction_not_supported",), blocks)


@serialized
def analyze_page(page, number: int, settings: Settings | None = None,
                 excluded_boxes: Sequence[Box] = (), prepared=None,
                 excluded_glyphs: Collection[int] | None = None) -> LayoutResult:
    """Reading-order layout of one page.

    Text inside ``excluded_boxes``, or glyphs whose char index is in
    ``excluded_glyphs`` (preferred: exactly the glyphs placed in table cells),
    is left out of the running text.
    """
    settings = settings or Settings()
    prepared = _characters(page, settings) if prepared is None else prepared
    font_info = getattr(prepared, 'font_mapping_info', {})
    font_warnings = font_info.get('warnings', ())
    memo = {}
    if hasattr(page, 'render') and hasattr(page, 'raw'):
        from ._native_visibility import filter_glyphs
        native_settings = replace(settings, ocr='off') if settings.ocr != 'off' else settings
        prepared = filter_glyphs(page, prepared, native_settings, memo)
    result = _analyze(page, number, settings, excluded_boxes, prepared, excluded_glyphs)
    if result.kind == 'regional' and len(result.paragraphs) > 1:
        # Extraction applies THR to regional blocks too. Native analysis must
        # expose that same final order rather than its intermediate region walk.
        from ._human_order import Element, order_elements
        ordered = order_elements([Element(i, block.bbox, block.text)
                                  for i, block in enumerate(result.paragraphs)], *page_size(page))
        blocks = tuple(result.paragraphs[i] for i in ordered.keys)
        result = replace(result, markdown='\n\n'.join(block.text for block in blocks), paragraphs=blocks,
                         lines=tuple(line for block in blocks for line in block.lines),
                         warnings=tuple(dict.fromkeys((*result.warnings, *ordered.warnings))))
    warnings = (*memo.get('native_visibility_warnings', ()), *font_warnings)
    result = replace(result, warnings=(*result.warnings, *warnings)) if warnings else result
    from ._native_inline_scripts import repair as repair_scripts
    result = repair_scripts(result, chars=prepared[1])
    from ._native_math_overlays import repair as repair_overlays
    result = repair_overlays(result, font_info.get('overlays', ()))
    from ._native_math_structure import repair as repair_math
    result = repair_math(page, result, chars=prepared[1], overlays=font_info.get('overlays', ()))
    from ._native_code import preserve
    result = preserve(result)
    from ._native_paragraphs import repair as repair_paragraphs
    result = repair_paragraphs(result, page_size(page), chars=prepared[1])
    from ._form_diagnostics import layout_result
    return layout_result(page, result)


def _analyze(page, number: int, settings: Settings, excluded_boxes: Sequence[Box] = (),
             prepared=None, excluded_glyphs: Collection[int] | None = None,
             shared: tuple | None = None, *, _normalized: bool = False, geometry=None) -> LayoutResult:
    """analyze_page; ``shared`` is ``(rows, line memo, lines)`` already built over the
    page's upright glyphs, used only when no glyph is left out."""
    prepared = prepared if prepared is not None else _characters(page, settings)
    glyphs, chars = prepared
    if not _normalized:
        from ._native_geometry import coordinate_scale, corrected_layout, geometry_candidate
        if geometry is not None:
            corrected = corrected_layout(page, number, settings, (glyphs, chars),
                                         excluded_boxes, excluded_glyphs, frame=geometry)
            if corrected is not None:
                return corrected
        scale = coordinate_scale(glyphs)
        if geometry_candidate(page, glyphs, scale):
            corrected = corrected_layout(page, number, settings, (glyphs, chars),
                                         excluded_boxes, excluded_glyphs, scale=scale)
            if corrected is not None:
                return corrected
    if not _reads_left_to_right(glyphs):
        from ._native_cjk_vertical import paragraphs as vertical_paragraphs
        selected = glyphs
        if excluded_glyphs:
            selected = [g for g in selected if g.index not in excluded_glyphs]
        if excluded_boxes:
            selected = [g for g in selected if not any(
                b.x0-1 <= (g.x0+g.x1)/2 <= b.x1+1 and b.y0-1 <= g.cy <= b.y1+1
                for b in excluded_boxes)]
        vertical_work = {}
        vertical = vertical_paragraphs(selected,_work=vertical_work)
        if vertical is not None:
            lines = tuple(line for block in vertical for line in block.lines)
            return LayoutResult(number,'native_vertical_cjk',None,.85,
                                '\n\n'.join(block.text for block in vertical),lines,
                                ('native_vertical_cjk_order',),vertical)
        filtered = bool(excluded_glyphs or excluded_boxes)
        result = _content_order(page, number, settings, (selected if filtered else glyphs, chars),
                                use_glyph_text=filtered)
        if vertical_work.get('limited'):
            result = replace(result,warnings=(*result.warnings,'native_vertical_cjk_limit_exceeded'))
        return result
    from ._reading_order import clean_glyphs
    glyphs, duplicates, overlap = clean_glyphs(
        glyphs, page=page, chars=chars,
        cluster_metadata=getattr(prepared, 'cluster_metadata', None))
    if duplicates:
        shared = None
    had_glyphs = bool(glyphs)
    if excluded_glyphs:
        glyphs = [g for g in glyphs if g.index not in excluded_glyphs]
        shared = None
    if excluded_boxes:
        glyphs = [g for g in glyphs if not any(
            b.x0 - 1 <= (g.x0 + g.x1) / 2 <= b.x1 + 1
            and b.y0 - 1 <= g.cy <= b.y1 + 1 for b in excluded_boxes)]
        shared = None
    from ._native_plot_panels import layout as plot_panel_layout
    from ._native_curved_lines import find as find_curved_lines
    curve_work = {}
    curves = find_curved_lines(glyphs, chars, _work=curve_work)
    panel_work = {}
    panels = plot_panel_layout(page, glyphs, chars, settings, curves, panel_work)
    if panels is not None:
        lines, blocks = panels
        warnings = ('native_lettered_panel_order',)
        if any(id(p) in {id(c) for c in curves} for p in blocks):
            warnings = (*warnings, 'native_curved_source_lines')
        if curve_work['limited']:
            warnings = (*warnings, 'native_curve_limit_exceeded')
        if panel_work.get('zones', {}).get('limited'):
            warnings = (*warnings, 'native_panel_zone_limit_exceeded')
        if duplicates:
            warnings = (*warnings, 'duplicate_text_removed')
        if overlap:
            warnings = (*warnings, 'overlapping_text')
        return LayoutResult(number, 'native_panels', None, .25 if overlap else .85,
                            '\n\n'.join(block.text for block in blocks), lines,
                            warnings, blocks)
    if curves:
        curved_ids = {g.index for p in curves for line in p.lines for group in line._groups for g in group}
        glyphs = [g for g in glyphs if g.index not in curved_ids]
        shared = None
    upright, turned = _split_upright(glyphs)
    side = (*curves, *(_side_paragraphs(turned, chars) if turned else ()))
    kind, split, confidence, lines, warnings, blocks = _upright_layout(
        upright, chars, settings, page_size(page)[0], *(shared[:2] if shared else ()))
    if kind in ('two_column', 'unsupported_layout') and len(lines) <= 500:
        from ._native_panels import panel_layout
        panels = panel_layout(page, upright, chars, settings)
        if panels is not None:
            lines, blocks = panels
            kind, split, confidence = 'native_panels', None, .85
            warnings = (*warnings, 'native_panel_order')
    if kind in ('two_column', 'multi_column'):
        blocks = _leading_headings(lines, blocks, page_size(page)[0], settings)
    if duplicates:
        warnings = (*warnings, "duplicate_text_removed")
    if overlap:
        warnings = (*warnings, "overlapping_text")
        confidence = min(confidence, 0.25)
    if kind == "blank" and side:
        kind, warnings = "single_column", ()
    elif kind == "blank" and had_glyphs and (excluded_boxes or excluded_glyphs):
        kind, warnings = "single_column", ("table_only_page",)
    if curves:
        warnings = (*warnings, 'native_curved_source_lines')
    if curve_work['limited']:
        warnings = (*warnings, 'native_curve_limit_exceeded')
    # Rotated text has no place in the column flow; it follows the page's text.
    blocks = (*blocks, *side)
    final_lines = (*lines, *(paragraph.lines[0] for paragraph in side))
    from ._native_ruby import order_lines as order_ruby
    ruby_work = {}
    blocks, final_lines = order_ruby(blocks, final_lines, chars, _work=ruby_work)
    if ruby_work['moved']:
        warnings = (*warnings, 'native_ruby_reading_order')
    if ruby_work['limited']:
        warnings = (*warnings, 'native_ruby_limit_exceeded')
    return LayoutResult(number, kind, split, confidence,
                        "\n\n".join(block.text for block in blocks),
                        final_lines, warnings, blocks)


def _leading_headings(lines, blocks, width, settings):
    """A prominent centered title above all body text precedes every column.

    A short title can fit completely inside one column or gutter; crossing a
    column split is not a necessary condition for being the page's heading.
    """
    typical = median([line.bbox.height for line in lines])
    body = [line for line in lines if line.bbox.height <= typical * 1.15]
    if not body:
        return blocks
    top = min(line.bbox.y0 for line in body)
    headings = [line for line in lines
                if line.bbox.height >= max(typical * 1.25, typical + 2)
                and line.bbox.y1 + 2 <= top
                and abs((line.bbox.x0 + line.bbox.x1 - width) / 2) <= max(3, typical * .5)]
    if not headings:
        return blocks
    chosen = {id(line) for line in headings}
    output = paragraph_blocks(headings, settings)
    for block in blocks:
        remaining = [line for line in block.lines if id(line) not in chosen]
        output.extend((block,) if len(remaining) == len(block.lines) else paragraph_blocks(remaining, settings))
    return tuple(output)


def _side_paragraphs(glyphs: Sequence[Glyph], raw: Sequence[str], *,
                     _bridge_budget: int = 65536, _work=None) -> tuple[Paragraph, ...]:
    """Rotated glyphs as paragraphs in content order, one per run of nearby characters."""
    runs: list[list[Glyph]] = []
    work = {} if _work is None else _work
    work.update(spent=0, limit=_bridge_budget, limited=False, joined=0)
    for glyph in sorted(glyphs, key=lambda g: g.index):
        if runs:
            previous = runs[-1][-1]
            size = max(previous.x1 - previous.x0, previous.y1 - previous.y0)
            distance = (abs((glyph.x0 + glyph.x1 - previous.x0 - previous.x1) / 2)
                        + abs(glyph.cy - previous.cy))
            gap = glyph.index - previous.index
            bridge = False
            if (distance <= 3 * size and 6 < gap <= 128 and len(runs[-1]) >= 2
                    and 0 <= previous.index < glyph.index < len(raw)
                    and len(glyph.char) == 1 and glyph.char in '0123456789'
                    and 0 < glyph.x1 - glyph.x0 <= (previous.x1 - previous.x0) * .8):
                before = runs[-1][-2]
                dy = glyph.cy - previous.cy
                dx = (glyph.x0 + glyph.x1 - previous.x0 - previous.x1) / 2
                if ((previous.cy - before.cy) * dy > 0 and 0 < abs(dy) <= size * 1.5
                        and abs(dx) <= size * .6 and abs(dy) >= abs(dx)):
                    cost = gap - 1
                    if work['spent'] + cost > _bridge_budget:
                        work['limited'] = True
                    else:
                        work['spent'] += cost
                        bridge = all(not c or c.isspace() for c in raw[previous.index+1:glyph.index])
            if (gap <= 6 or bridge) and distance <= 3 * size:
                work['joined'] += int(bridge)
                runs[-1].append(glyph)
                continue
        runs.append([glyph])
    paragraphs = []
    for run in runs:
        groups = tuple(tuple(group) for group in _word_groups(run, raw))
        text = " ".join("".join(g.char for g in group) for group in groups)
        box = Box(min(g.x0 for g in run), min(g.y0 for g in run),
                  max(g.x1 for g in run), max(g.y1 for g in run))
        paragraphs.append(Paragraph(text, box, (TextLine(text, box, groups),)))
    return tuple(paragraphs)


def _prose_columns(lines: Sequence[TextLine], page_width: float,
                   settings: Settings) -> list[tuple[float, float]]:
    """Column extents ``(x0, x1)`` of a page set in several prose columns, or [].

    Columns are where many body lines overlap horizontally; a gutter is a strip at
    least 5 pt wide that few lines cross, so a heading or two spanning the columns
    cannot hide it. Every column needs enough body lines and must read as prose: a
    table's short cells are left to row order.
    """
    body = [line for line in lines
            if len(line.text) >= settings.minimum_line_characters
            and line.bbox.width >= page_width * 0.08]
    if len(body) < settings.minimum_column_lines * 2:
        return []
    size = int(math.ceil(page_width)) + 2
    events: dict[int, int] = {}
    for line in body:
        left = max(0, min(size, int(line.bbox.x0)))
        right = max(0, min(size, int(math.ceil(line.bbox.x1))))
        events[left] = events.get(left, 0) + 1
        events[right] = events.get(right, 0) - 1
    edges = sorted(events)
    coverage, running = [], 0
    for left, right in zip(edges, edges[1:]):
        running += events[left]
        coverage.append((left, right, running))
    threshold = max(1, 0.15 * max((count for _, _, count in coverage), default=0))
    extents: list[list[float]] = []
    for left, right, count in coverage:
        if count <= threshold:
            continue
        if extents and left - extents[-1][1] < 5:  # a gutter is at least 5 pt wide
            extents[-1][1] = right
        else:
            extents.append([left, right])
    columns = []
    for x0, x1 in extents:
        members = [line for line in body if x0 <= (line.bbox.x0 + line.bbox.x1) / 2 <= x1]
        prose = sum(len(line.text.split()) >= 5 for line in members)
        if len(members) >= settings.minimum_column_lines and prose >= 0.5 * len(members):
            columns.append((x0, x1))
        elif len(members) >= settings.minimum_column_lines:
            return []  # A column of short cells: a table, not prose.
    return columns if len(columns) >= 2 else []


def _column_blocks(lines: Sequence[TextLine], gutters: Sequence[float],
                   settings: Settings) -> tuple[list[Paragraph], float]:
    """Read each band column by column, left to right, then the full-width row below it.

    Returns the paragraphs and the share of lines that sit inside a column.
    """
    rows: list[list[TextLine]] = []
    for line in sorted((line for line in lines
                        if any(line.bbox.x0 < g - 4 and line.bbox.x1 > g + 4 for g in gutters)),
                       key=lambda line: (line.y, line.bbox.x0)):
        if rows and _same_row(rows[-1][0], line):
            rows[-1].append(line)
        else:
            rows.append([line])
    separators = {id(line) for row in rows for line in row}
    bands: list[list[TextLine]] = [[] for _ in range(len(rows) + 1)]
    for line in lines:
        if id(line) in separators:
            continue
        for number, row in enumerate(rows):
            if _same_row(row[0], line):
                row.append(line)
                break
            if line.y < row[0].y:
                bands[number].append(line)
                break
        else:
            bands[-1].append(line)
    output: list[Paragraph] = []
    for number, band in enumerate(bands):
        columns: list[list[TextLine]] = [[] for _ in range(len(gutters) + 1)]
        for line in band:
            columns[bisect_left(gutters, (line.bbox.x0 + line.bbox.x1) / 2)].append(line)
        for column in columns:
            output.extend(paragraph_blocks(column, settings))
        if number < len(rows):
            output.extend(Paragraph(line.text, line.bbox, (line,))
                          for line in sorted(rows[number], key=lambda line: line.bbox.x0))
    return output, 1.0 - len(separators) / max(1, len(lines))


def char_source(chars: Sequence[str], other: str = "\0", empty: str = "\0") -> str:
    """``chars`` as one string indexed like them: an entry that is not exactly one
    character becomes ``other`` (``empty`` if it is empty).

    Most pages have only single characters; they are joined without a per-entry step.
    """
    if set(map(len, chars)) <= {1}:
        return "".join(chars)
    return "".join([c if len(c) == 1 else other if c else empty for c in chars])


def _split_upright(glyphs: Sequence[Glyph]) -> tuple[list[Glyph], list[Glyph]]:
    """Upright glyphs and turned ones, each in order."""
    if _native is not None:
        return _native.split_upright(_as_list(glyphs))
    upright = [g for g in glyphs if g.upright]
    return upright, ([g for g in glyphs if not g.upright] if len(upright) < len(glyphs) else [])


def _wide_rows(lines: Sequence[TextLine], minimum_characters: int) -> int:
    """Rows (lines within 4 pt of a row's first line) holding 3+ lines of enough text."""
    if _native is not None:
        return _native.wide_rows(lines, minimum_characters)
    rows: list[list[TextLine]] = []
    for line in lines:
        if len(line.text) < minimum_characters:
            continue
        if rows and abs(rows[-1][0].y - line.y) <= 4:
            rows[-1].append(line)
        else:
            rows.append([line])
    return sum(len(row) >= 3 for row in rows)


def _upright_layout(glyphs: Sequence[Glyph], chars: Sequence[str], settings: Settings,
                    page_width: float, rows: Sequence | None = None,
                    memo: dict | None = None) -> tuple:
    """Column detection and paragraphs for horizontal glyphs.

    ``rows`` and ``memo`` may come from earlier ``_get_lines`` work over these glyphs.
    Returns ``(kind, split_x, confidence, lines, warnings, paragraphs)``.
    """
    text_rows = (rows if rows is not None else _text_rows(glyphs)) if glyphs else []
    memo = {} if memo is None else memo
    lines = _get_lines(glyphs, chars, settings, rows=text_rows, memo=memo)
    if not lines:
        return "blank", None, 0.0, (), ("no_text_layer",), ()

    def narrow_lines() -> list[TextLine]:
        """Lines split at gaps over 15 pt; the same lines when no kept gap is wider."""
        if memo.get("largest_kept_gap", math.inf) <= 15:
            return lines
        return _get_lines(glyphs, chars, settings, maximum_gap=15, rows=text_rows, memo=memo)

    from ._reading_order import changing_columns
    regional = changing_columns(lines, settings)
    if regional is not None:
        from ._native_regions import channels, regional_blocks, reline
        found = channels(text_rows, line_gap_factor=settings.line_gap_factor)
        candidate = reline(lines, found, chars, settings)
        if len(candidate) != len(lines):
            blocks = regional_blocks(candidate, found, settings)
            if blocks is not None:
                return ("native_panels", None, .75, tuple(candidate), (), tuple(blocks))
        return ("regional", None, 0.75, tuple(lines), (), tuple(regional))

    if _wide_rows(lines, settings.minimum_line_characters) >= settings.minimum_column_lines:
        # Narrow gutters can join neighbouring columns into one line; shorter gaps
        # then reveal the columns, as in the two-column pass.
        columns = (_prose_columns(lines, page_width, settings)
                   or _prose_columns(narrow_lines(), page_width, settings))
        if columns:
            gutters = [(left[1] + right[0]) / 2 for left, right in zip(columns, columns[1:])]
            lines = _get_lines(glyphs, chars, settings, rows=text_rows, memo=memo,
                               column_splits=gutters, gutter_gap=8.0)
            blocks, confidence = _column_blocks(lines, gutters, settings)
            return ("multi_column", None, confidence, tuple(lines), (), tuple(blocks))
        blocks = tuple(Paragraph(line.text, line.bbox, (line,)) for line in lines)
        return ("unsupported_layout", None, 0.0, tuple(lines), ("more_than_two_columns",),
                blocks)
    split, confidence = _column_split(lines, page_width, settings)
    if split is None:
        candidates = narrow_lines()
        split, candidate_confidence = _column_split(candidates, page_width, settings,
                                                   require_alignment=True)
        if split is not None:
            confidence = candidate_confidence
    if split is not None:
        lines = _get_lines(glyphs, chars, settings, column_split=split, rows=text_rows,
                           memo=memo)
        refined_split, refined_confidence = _column_split(lines, page_width, settings)
        if refined_split is not None:
            split, confidence = refined_split, refined_confidence
    segmented = (_gutter_columns(glyphs, chars, settings, text_rows, memo, lines, split, page_width)
                 if split is not None else _numeric_panels(chars, settings, text_rows, lines))
    if segmented is not None:
        lines, blocks = segmented
    else:
        blocks = (_two_column_blocks(lines, split, settings) if split is not None
                  else paragraph_blocks(lines, settings))
    warnings = ("low_column_confidence",) if split is None and confidence > 0 else ()
    return ("two_column" if split is not None else "single_column", split, confidence,
            tuple(lines), warnings, tuple(blocks))


def _visible_characters(page, settings: Settings) -> Counter:
    textpage = page.get_textpage()
    try:
        if textpage.count_chars() > settings.max_chars_per_page:
            raise ValueError("char_limit_exceeded")
        text = textpage.get_text_bounded()
    finally:
        textpage.close()
    return Counter(char for char in text if char.isprintable() and not char.isspace())


def _appearance_may_add_text(page, settings: Settings) -> bool:
    """Whether flattening could add characters to the page.

    PDFium flattens only annotation appearance streams, never popups. Links without
    an appearance, and appearances with neither text objects (``BT``) nor nested
    forms (``Do``), such as a highlight's tinted box, add no character, so their
    pages keep their text as it is. An appearance that cannot be read here is left
    to the flattened copy to decide.
    """
    handle = page.raw
    normal = pdfium_raw.FPDF_ANNOT_APPEARANCEMODE_NORMAL
    count = pdfium_raw.FPDFPage_GetAnnotCount(handle)
    if count > MAX_ANNOTATION_OBJECTS:
        raise ValueError("annotation_object_limit_exceeded")
    remaining = (settings.max_chars_per_page + 1) * 2
    object_budget = [MAX_ANNOTATION_OBJECTS - count]
    for position in range(count):
        annotation = pdfium_raw.FPDFPage_GetAnnot(handle, position)
        if not annotation:
            continue
        try:
            if (not pdfium_raw.FPDFAnnot_HasKey(annotation, b"AP")
                    or pdfium_raw.FPDFAnnot_GetSubtype(annotation) == pdfium_raw.FPDF_ANNOT_POPUP):
                continue
            size = pdfium_raw.FPDFAnnot_GetAP(annotation, normal, None, 0)
            if size <= 2:
                return True
            remaining -= size
            if remaining < 0:
                raise ValueError("annotation_text_limit_exceeded")
            buffer = (ctypes.c_ushort * (size // 2))()
            pdfium_raw.FPDFAnnot_GetAP(annotation, normal, buffer, size)
            content = bytes(buffer).decode("utf-16-le", "replace")
            if "BT" in content:
                return True
            # Nested forms (a highlight's transparency group): look for text inside.
            if "Do" in content and _appearance_objects_have_text(annotation, object_budget):
                return True
        finally:
            pdfium_raw.FPDFPage_CloseAnnot(annotation)
    return False


def _appearance_objects_have_text(annotation, budget=None) -> bool:
    """Whether the parsed normal appearance holds a text object; True if unparsed."""
    count = pdfium_raw.FPDFAnnot_GetObjectCount(annotation)
    if count <= 0:
        return True
    # Lazy DFS: a forged count or cyclic Form must not allocate an enormous list
    # or loop forever before the ordinary page character budget is checked.
    pending = [(annotation, count, 0, 0)]
    budget = [MAX_ANNOTATION_OBJECTS] if budget is None else budget
    while pending:
        parent, count, index, depth = pending.pop()
        if index >= count:
            continue
        budget[0] -= 1
        if budget[0] < 0 or depth >= 15:
            raise ValueError("annotation_object_limit_exceeded")
        pending.append((parent, count, index + 1, depth))
        obj = (pdfium_raw.FPDFFormObj_GetObject(parent, index) if depth else
               pdfium_raw.FPDFAnnot_GetObject(parent, index))
        if not obj:
            return True
        kind = pdfium_raw.FPDFPageObj_GetType(obj)
        if kind == pdfium_raw.FPDF_PAGEOBJ_TEXT:
            return True
        if kind == pdfium_raw.FPDF_PAGEOBJ_FORM:
            nested = pdfium_raw.FPDFFormObj_CountObjects(obj)
            if nested < 0:
                return True
            pending.append((obj, nested, 0, depth + 1))
    return False


_SWITCH: list = []  # [function or None] once probed


def _text_only_switch():
    """FPDF_SetTextOnlyParsing of a PDFium built with sailing_pdf's patch, else None.

    Pages loaded while it is on skip path painting and clipping, which text
    extraction never uses; such pages must not be rendered or searched for tables.
    """
    if not _SWITCH:
        function = getattr(_engine.LIBRARY, "FPDF_SetTextOnlyParsing", None)  # absent in stock PDFium
        if function is not None:
            function.argtypes, function.restype = [ctypes.c_int], None
        _SWITCH.append(function)
    return _SWITCH[0]


_ROTATIONS = (0, 90, 180, 270)


class _TextPage:
    """A text page of a ``_TextOnlyPage``, making the calls pypdfium2's PdfTextPage makes."""

    __slots__ = ("raw", "_page")

    def __init__(self, raw, page: "_TextOnlyPage"):
        self.raw, self._page = raw, page

    def count_chars(self) -> int:
        count = pdfium_raw.FPDFText_CountChars(self.raw)
        if count == -1:
            raise pdfium.PdfiumError("Failed to get character count.")
        return count

    def get_text_bounded(self) -> str:
        left, bottom, right, top = self._page.get_bbox()
        args = (self.raw, left, top, right, bottom)
        count = pdfium_raw.FPDFText_GetBoundedText(*args, None, 0)
        if count <= 0:
            return ""
        buffer = (ctypes.c_ushort * count)()
        pdfium_raw.FPDFText_GetBoundedText(*args, buffer, count)
        return codecs.decode(buffer, "utf-16-le", errors="ignore")

    def close(self) -> None:
        if self.raw is not None:
            pdfium_raw.FPDFText_ClosePage(self.raw)
            self.raw = None


class _TextOnlyPage:
    """A page for text extraction without pypdfium2's object tracking.

    It offers the calls the text path makes (rotation, boxes, text page, close),
    each as pypdfium2's PdfPage makes it; it must be closed before its document.
    """

    __slots__ = ("raw", "_document")

    def __init__(self, raw, document):
        self.raw, self._document = raw, document  # the document outlives its page

    def get_rotation(self) -> int:
        rotation = pdfium_raw.FPDFPage_GetRotation(self.raw)
        if rotation == -1:
            raise pdfium.PdfiumError("Failed to get page rotation.")
        return _ROTATIONS[rotation]

    def get_bbox(self) -> tuple:
        rect = pdfium_raw.FS_RECTF()
        if not pdfium_raw.FPDF_GetPageBoundingBox(self.raw, rect):
            raise pdfium.PdfiumError("Failed to get page bounding box.")
        return (rect.left, rect.bottom, rect.right, rect.top)

    def get_mediabox(self, fallback_ok: bool = True):
        values = ctypes.c_float(), ctypes.c_float(), ctypes.c_float(), ctypes.c_float()
        if not pdfium_raw.FPDFPage_GetMediaBox(self.raw, *values):
            return (0, 0, 612, 792) if fallback_ok else None
        return tuple(v.value for v in values)

    def get_textpage(self) -> _TextPage:
        raw = pdfium_raw.FPDFText_LoadPage(self.raw)
        if not raw:
            raise pdfium.PdfiumError("Failed to load text page.")
        return _TextPage(raw, self)

    def close(self) -> None:
        if self.raw is not None:
            pdfium_raw.FPDF_ClosePage(self.raw)
            self.raw = None


def _load_page(pdf, index: int, text_only: bool):
    """Page ``index``; text-only pages are lightweight and may skip vector paths."""
    if not text_only or getattr(pdf, "formenv", None) is not None:
        return pdf[index]
    switch = _text_only_switch()
    if switch is not None:
        switch(1)
    try:
        raw = pdfium_raw.FPDF_LoadPage(pdf.raw, index)
    finally:
        if switch is not None:
            switch(0)
    if not raw:
        raise pdfium.PdfiumError("Failed to load page.")
    return _TextOnlyPage(raw, pdf)


class PageLoader:
    """Loads pages with annotation appearances merged in when that is safe.

    Filled form fields, text comments and stamps then read in place, as a viewer
    shows them. PDFium flattens irreversibly and can lose a page's font encodings,
    so it flattens in a second open copy of the file, and that page is used only
    if every character of the original survives. The file itself never changes.
    """

    def __init__(self, pdf, source, password: str, settings: Settings):
        self._pdf, self._source, self._password, self._settings = pdf, source, password, settings
        self._scratch = None
        self._flat: dict[int, bool] = {}

    def load(self, index: int, text_only: bool = False):
        """Page ``index``; ``text_only`` pages serve text extraction only."""
        page = _load_page(self._pdf, index, text_only)
        use_flat = self._flat.get(index)
        if use_flat is None:
            try:
                use_flat = self._flat[index] = (_appearance_may_add_text(page, self._settings)
                                                and self._flatten(page, index))
            except BaseException:
                page.close()
                raise
        if not use_flat:
            return page
        page.close()
        return _load_page(self._scratch, index, text_only)

    def _flatten(self, page, index: int) -> bool:
        original = _visible_characters(page, self._settings)
        if self._scratch is None:
            # An edited Document passes a callable: its current state, not the input.
            source = self._source() if callable(self._source) else self._source
            self._scratch = open_pdf(source, self._settings, self._password)
        flat = self._scratch[index]
        try:
            if (pdfium_raw.FPDFPage_Flatten(flat.raw, pdfium_raw.FLAT_NORMALDISPLAY)
                    != pdfium_raw.FLATTEN_SUCCESS):
                return False
        finally:
            flat.close()
        flat = self._scratch[index]  # PDFium requires reloading a flattened page.
        try:
            return not original - _visible_characters(flat, self._settings)
        finally:
            flat.close()

    def reset(self) -> None:
        """Forget flattening decisions and the flattened copy (the document was edited)."""
        self._flat.clear()
        scratch, self._scratch = self._scratch, None
        if scratch is not None:
            scratch.close()

    def close(self) -> None:
        # A closed Document can outlive its input. Do not keep a second
        # reference to the entire byte buffer (or memory map) in its loader.
        self._source, self._password = None, ""
        self.reset()


def read_source(source, settings: Settings, *, check=None) -> Path | bytes:
    """Return a checked local path, or the bytes of in-memory/stream input."""
    if check is not None:
        check()
    if isinstance(source, ctypes.Array):  # a mapped file, see _map_file
        if len(source) > settings.max_pdf_bytes:
            raise ValueError("pdf_size_limit_exceeded")
        return source
    if isinstance(source, (bytes, bytearray, memoryview)):
        size = source.nbytes if isinstance(source, memoryview) else len(source)
        if size > settings.max_pdf_bytes:
            raise ValueError("pdf_size_limit_exceeded")
        data = bytes(source)
    elif hasattr(source, "read"):
        size = 0
        with io.BytesIO() as buffer:
            while True:
                if check is not None:
                    check()
                chunk = source.read(min(65536, settings.max_pdf_bytes + 1 - size))
                if check is not None:
                    check()
                if not isinstance(chunk, bytes):
                    raise TypeError("pdf_stream_must_be_binary")
                size += len(chunk)
                if size > settings.max_pdf_bytes:
                    raise ValueError("pdf_size_limit_exceeded")
                if not chunk:
                    break
                buffer.write(chunk)
            data = buffer.getvalue()
    else:
        path = Path(source)
        if not path.is_file():
            raise FileNotFoundError("pdf_not_found")
        if path.stat().st_size > settings.max_pdf_bytes:
            raise ValueError("pdf_size_limit_exceeded")
        if check is not None:
            check()
        return path
    if len(data) > settings.max_pdf_bytes:
        raise ValueError("pdf_size_limit_exceeded")
    if check is not None:
        check()
    return data


@serialized
def open_pdf(source: PdfSource, settings: Settings, password: str = ""):
    """Open a path, bytes-like object or binary stream with PDFium."""
    if not isinstance(password, str):
        raise ValueError("invalid_password")
    source = read_source(source, settings)
    # Loaded here rather than by PdfDocument(source), which leaves a document PDFium
    # parses but finds no pages in open, with its file (locked on Windows) and memory.
    secret = (password + "\x00").encode("utf-8") if password else None
    if isinstance(source, Path):
        name = (str(source) + "\x00").encode("utf-8", "strict" if os.name == "nt" else "surrogateescape")
        handle = pdfium_raw.FPDF_LoadDocument(name, secret)
    else:
        handle = pdfium_raw.FPDF_LoadMemDocument64(source, len(source), secret)
    if not handle:
        # PDFium sets the last error only when a load fails; it is stale after a success.
        if pdfium_raw.FPDF_GetLastError() == pdfium_raw.FPDF_ERR_PASSWORD:
            raise ValueError("pdf_password_invalid" if password else "pdf_password_required")
        raise ValueError("pdf_open_failed")
    if pdfium_raw.FPDF_GetPageCount(handle) < 1:
        pdfium_raw.FPDF_CloseDocument(handle)
        raise ValueError("pdf_open_failed")
    pdf = pdfium.PdfDocument(handle)
    if not isinstance(source, Path):
        pdf._data_holder.append(source)  # PDFium reads in-memory input in place until closed
    if len(pdf) > settings.max_pages:
        pdf.close()
        raise ValueError("page_limit_exceeded")
    return pdf


def _map_file(path: Path):
    """The file as a copy-on-write memory map PDFium reads in place, else the path."""
    try:
        with path.open("rb") as stream:
            mapped = mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_COPY)
    except (OSError, ValueError):  # empty or unmappable files
        return path
    return (ctypes.c_char * len(mapped)).from_buffer(mapped)


@serialized
def analyze_pdf(source: PdfSource, settings: Settings | None = None,
                password: str = "") -> list[LayoutResult]:
    """Text layout only; use sailing_pdf.extract() to include tables and assets."""
    settings = settings or Settings()
    source = read_source(source, settings)
    if isinstance(source, Path):
        source = _map_file(source)  # Page reads without a system call per block.
    pdf = open_pdf(source, settings, password)
    loader = PageLoader(pdf, source, password, settings)
    try:
        results = []
        for index in range(len(pdf)):
            page = loader.load(index, text_only=True)
            try:
                prepared = _characters(page, settings)
                from ._native_visibility import needs_geometry, needs_geometry_before_layout
                # Decide what does not depend on the layout first: such a page is
                # analyzed once, with its paths, instead of twice.
                early = needs_geometry_before_layout(page, prepared[0], prepared=prepared)
                if not early:
                    result = analyze_page(page, index + 1, settings, prepared=prepared)
                if early or needs_geometry(page, prepared[0], result, prepared=prepared):
                    page.close()
                    page = loader.load(index, text_only=False)
                    result = analyze_page(page, index + 1, settings, prepared=prepared)
                results.append(result)
            finally:
                page.close()
        return results
    finally:
        loader.close()
        pdf.close()
