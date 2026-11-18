# SPDX-License-Identifier: Apache-2.0
"""Existing-text editing using source spans from the bundled PDFium."""
from __future__ import annotations

import ctypes as c
import math
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass

from . import _edit, _engine
from ._content_ops import rewrite
from ._engine import pdfium_raw as raw
from .paper_columnfix import Box, _text_only_switch


MAX_MATCHES = 10_000
_DUPLICATE_DISTANCE = 1.5
_BOX_TOLERANCE = 0.002
_STYLE_VERTICAL = 1
_STYLE_TYPE3 = 2
_STYLE_ACTUAL_TEXT = 4
_STYLE_TEXT_CLIP = 8
_STYLE_UNSUPPORTED = 16


@dataclass(frozen=True)
class Replacement:
    """One changed occurrence, with its original box in visible page points."""

    rect: Box
    old: str
    new: str
    font: str
    fallback: bool
    scale: float
    visible: bool


def _bind(name, result, *arguments):
    function = getattr(_engine.LIBRARY, name, None)
    if function is not None:
        function.argtypes = arguments
        function.restype = result
    return function


_object = raw.FPDF_PAGEOBJECT
_unsigned = c.c_ulong
_pointer = c.POINTER
_bool = raw.FPDF_BOOL
_version = _bind("FPDF_SailingTextEditingVersion", c.c_int)
_source_span = _bind("FPDFTextObj_GetSourceSpan", _bool, _object, _pointer(c.c_int),
                     _pointer(_unsigned), _pointer(_unsigned), _pointer(c.c_int))
_count_codes = _bind("FPDFTextObj_CountCodes", c.c_int, _object)
_code_info = _bind("FPDFTextObj_GetCodeInfo", _bool, _object, c.c_int, _pointer(c.c_uint32),
                    _pointer(raw.FS_RECTF), _pointer(c.c_float))
_code_bytes = _bind("FPDFTextObj_GetCodeBytes", _unsigned, _object, c.c_int, c.c_void_p, _unsigned)
_get_stream = _bind("FPDFPage_GetContentStream", _unsigned, raw.FPDF_PAGE, c.c_int,
                    c.c_void_p, _unsigned)
_set_stream = _bind("FPDFPage_SetContentStream", _bool, raw.FPDF_PAGE, c.c_int, c.c_void_p, _unsigned)
_font_code = _bind("FPDFFont_GetCharcode", _bool, raw.FPDF_FONT, c.c_uint32,
                   _pointer(c.c_uint32), _pointer(_bool))
_copy_style = _bind("FPDFTextObj_CopyEditStyle", c.c_int, _object, _object)


def require_engine():
    if not _engine.TEXT_EDITING or _version() != 1:
        raise ValueError("text_editing_needs_sailing_engine")


def _load_full_page(pdf, index):
    # The parser records no source spans while the text-only switch is enabled.
    # This operates on the source PDF handle, including when forms are present.
    switch = _text_only_switch()
    if switch is not None:
        switch(0)
    try:
        return pdf[index]
    except _engine.PdfiumError:
        raise ValueError("page_load_failed") from None


def _validated_text(value, name):
    value = _edit._text(value, name)
    if not value or any(0xD800 <= ord(char) <= 0xDFFF for char in value):
        raise ValueError(f"invalid_{name}")
    return value


def _address(pointer):
    return c.cast(pointer, c.c_void_p).value


def _union(boxes):
    boxes = tuple(boxes)
    return Box(min(box.x0 for box in boxes), min(box.y0 for box in boxes),
               max(box.x1 for box in boxes), max(box.y1 for box in boxes))


def _contains(area, box):
    return (area.x0 <= box.x0 and area.y0 <= box.y0
            and area.x1 >= box.x1 and area.y1 >= box.y1)


def _overlaps(first, second, margin):
    return (first.x0 <= second.x1 + margin and first.x1 >= second.x0 - margin
            and first.y0 <= second.y1 + margin and first.y1 >= second.y0 - margin)


def _find(text_page, text, match_case, whole_word):
    flags = (raw.FPDF_MATCHCASE if match_case else 0) | (raw.FPDF_MATCHWHOLEWORD if whole_word else 0)
    _buffer, needle = _edit._wide(text)
    search = raw.FPDFText_FindStart(text_page, needle, flags, 0)
    if not search:
        return
    try:
        while raw.FPDFText_FindNext(search):
            start = raw.FPDFText_GetSchResultIndex(search)
            count = raw.FPDFText_GetSchCount(search)
            yield range(start, start + count)
    finally:
        raw.FPDFText_FindClose(search)


def _native_bounds(text_page, index):
    left, right, bottom, top = (c.c_double() for _ in range(4))
    if not raw.FPDFText_GetCharBox(text_page, index, left, right, bottom, top):
        raise ValueError("text_geometry_failed")
    return left.value, bottom.value, right.value, top.value


def _read_bytes(function, obj, index):
    length = function(obj, index, None, 0)
    if not length:
        return b""
    buffer = c.create_string_buffer(length)
    if function(obj, index, buffer, length) != length:
        raise ValueError("text_source_read_failed")
    return buffer.raw


@dataclass
class _Char:
    index: int
    text: str
    obj: object
    bounds: tuple[float, float, float, float]
    box: Box
    origin: tuple[float, float]
    matrix: object
    size: float


@dataclass
class _Code:
    value: int
    bounds: tuple[float, float, float, float]
    advance: float


def _read_codes(obj):
    code, rect, advance = c.c_uint32(), raw.FS_RECTF(), c.c_float()
    codes = []
    for index in range(_count_codes(obj)):
        if (not _code_info(obj, index, code, rect, advance)
                or not math.isfinite(advance.value)):
            raise ValueError("text_code_mapping_failed")
        codes.append(_Code(code.value, (rect.left, rect.bottom, rect.right, rect.top),
                           advance.value))
    return codes


def _span(obj):
    index, start, end, kind = c.c_int(), _unsigned(), _unsigned(), c.c_int()
    if not _source_span(obj, index, start, end, kind):
        raise ValueError("text_source_span_unsupported")
    if index.value < 0:
        raise ValueError("text_in_form_xobject_unsupported")
    return index.value, start.value, end.value, kind.value


@dataclass
class _TextObject:
    handle: object

    def __post_init__(self):
        self.flags = _copy_style(self.handle, None)
        if self.flags < 0:
            raise ValueError("text_code_mapping_failed")
        self.font = raw.FPDFTextObj_GetFont(self.handle)
        self.codes = _read_codes(self.handle)
        self.by_bounds = defaultdict(list)
        for index, code in enumerate(self.codes):
            self.by_bounds[code.bounds].append(index)

    def validate(self, *, replacing):
        if self.flags & _STYLE_ACTUAL_TEXT:
            raise ValueError("actual_text_unsupported")
        if self.flags & _STYLE_VERTICAL:
            raise ValueError("vertical_text_unsupported")
        if self.flags & _STYLE_TEXT_CLIP or replacing and self.flags & _STYLE_UNSUPPORTED:
            raise ValueError("text_graphics_state_unsupported")
        return _span(self.handle)

    def code_for(self, char):
        indices = self.by_bounds.get(char.bounds)
        if not indices:
            indices = [index for index, code in enumerate(self.codes)
                       if max(abs(a - b) for a, b in zip(code.bounds, char.bounds)) <= _BOX_TOLERANCE]
        if len(indices) > 1:
            value = _mapped_code(self.font, char.text, glyph_required=False)
            indices = [index for index in indices if self.codes[index].value == value]
        if len(indices) != 1:
            raise ValueError("text_code_mapping_failed")
        return indices[0]

    def encoded_codes(self):
        return [(_read_bytes(_code_bytes, self.handle, index), code.advance)
                for index, code in enumerate(self.codes)]


def _mapped_code(font, text, *, glyph_required=True):
    if len(text) == 1:
        code, glyph = c.c_uint32(), _bool()
        if _font_code(font, ord(text), code, glyph) and (glyph.value or not glyph_required):
            return code.value
    return None


class _PageText:
    def __init__(self, page, text):
        self.page = page
        self.text = text
        self.geometry = _edit._Geometry(page)
        self.chars: dict[int, _Char | None] = {}
        self.objects: dict[int, _TextObject] = {}

    def object(self, handle):
        key = _address(handle)
        if key not in self.objects:
            self.objects[key] = _TextObject(handle)
        return self.objects[key]

    def char(self, index):
        if index in self.chars:
            return self.chars[index]
        char = None
        obj = raw.FPDFText_GetTextObject(self.text, index)
        code = raw.FPDFText_GetUnicode(self.text, index)
        if obj and code and not raw.FPDFText_IsGenerated(self.text, index):
            bounds = _native_bounds(self.text, index)
            x, y, matrix = c.c_double(), c.c_double(), raw.FS_MATRIX()
            if (not raw.FPDFText_GetCharOrigin(self.text, index, x, y)
                    or not raw.FPDFText_GetMatrix(self.text, index, matrix)):
                raise ValueError("text_geometry_failed")
            char = _Char(index, chr(code), obj, bounds, self.geometry.visible_box(*bounds),
                         (x.value, y.value), matrix, raw.FPDFText_GetFontSize(self.text, index))
        self.chars[index] = char
        return char

    def lines(self, indexes):
        line = []
        for index in indexes:
            char = self.char(index)
            if char is None:
                if line and raw.FPDFText_GetUnicode(self.text, index) in (10, 13):
                    yield line
                    line = []
                continue
            if line and not _same_line(line[0], char):
                yield line
                line = []
            line.append(char)
        if line:
            yield line

    def piece(self, char):
        # PDFium emits adjacent character entries at the same glyph origin and
        # bounds for a ToUnicode sequence or a decomposed ligature.
        index = char.index
        while index > 0 and _same_piece(self.char(index - 1), char):
            index -= 1
        last = self.text.count_chars()
        piece = []
        while index < last:
            candidate = self.char(index)
            if not _same_piece(candidate, char):
                break
            piece.append(candidate)
            index += 1
        return piece


def _same_piece(first, second):
    return (first is not None and _address(first.obj) == _address(second.obj)
            and first.bounds == second.bounds and first.origin == second.origin)


def _same_line(first, char):
    matrix = first.matrix
    length = math.hypot(matrix.a, matrix.b)
    if not length:
        return first.bounds == char.bounds
    dx = char.origin[0] - first.origin[0]
    dy = char.origin[1] - first.origin[1]
    distance = abs(matrix.a * dy - matrix.b * dx) / length
    height = abs(matrix.a * matrix.d - matrix.b * matrix.c) / length * first.size
    return distance <= max(0.75, height * 0.55)


def search(pdf, index, value, *, match_case, whole_word):
    require_engine()
    value = _validated_text(value, "text")
    result = []
    with closing(_load_full_page(pdf, index)) as page, closing(page.get_textpage()) as text:
        content = _PageText(page, text)
        with closing(_find(text, value, match_case, whole_word)) as matches:
            for number, indexes in enumerate(matches, 1):
                if number > MAX_MATCHES:
                    raise ValueError("too_many_matches")
                result.extend(_union(char.box for char in line) for line in content.lines(indexes))
    return result


@dataclass
class _Match:
    rect: Box
    chars: list[_Char]
    old: str
    new: str
    removal: dict[int, set[int]]
    pieces: list[tuple[_Char, _TextObject, int]]
    prefix: str
    suffix: str


def _match(content, chars, old, new):
    selected = {char.index for char in chars}
    removal = defaultdict(set)
    pieces = []
    prefix, suffix = [], []
    for char in chars:
        obj = content.object(char.obj)
        # Reject ActualText and Forms before matching their synthetic geometry.
        obj.validate(replacing=False)
        code_index = obj.code_for(char)
        key = _address(char.obj)
        if code_index in removal[key]:
            continue
        removal[key].add(code_index)
        piece = content.piece(char)
        pieces.append((piece[0], obj, code_index))
        for extra in piece:
            if extra.index not in selected:
                (prefix if extra.index < char.index else suffix).append(extra.text)
    return _Match(_union(char.box for char in chars), chars, old, new, removal, pieces,
                  "".join(prefix), "".join(suffix))


def _duplicates(content, match):
    groups = defaultdict(list)
    for char, obj, index in match.pieces:
        groups[_address(obj.handle)].append((obj, index, char))
    for index in range(raw.FPDFPage_CountObjects(content.page)):
        handle = raw.FPDFPage_GetObject(content.page, index)
        key = _address(handle)
        if key in groups or raw.FPDFPageObj_GetType(handle) != raw.FPDF_PAGEOBJ_TEXT:
            continue
        left, bottom, right, top = (c.c_float() for _ in range(4))
        if not raw.FPDFPageObj_GetBounds(handle, left, bottom, right, top):
            continue
        extent = content.geometry.visible_box(left.value, bottom.value, right.value, top.value)
        if not _overlaps(match.rect, extent, _DUPLICATE_DISTANCE):
            continue
        obj = content.object(handle)
        for group in groups.values():
            # Compare encoded glyphs for a shared font; otherwise map each
            # Unicode character to the candidate font's code.
            group.sort(key=lambda part: part[1])
            sequence = []
            for source, source_index, char in group:
                code = source.codes[source_index]
                value = (code.value if _address(source.font) == _address(obj.font)
                         else _mapped_code(obj.font, char.text, glyph_required=False))
                sequence.append((value, code.bounds))
            for start in range(len(obj.codes) - len(sequence) + 1):
                candidates = obj.codes[start:start + len(sequence)]
                if all(candidate.value == value and
                       max(abs(a - b) for a, b in zip(candidate.bounds, bounds)) <= _DUPLICATE_DISTANCE
                       for candidate, (value, bounds) in zip(candidates, sequence)):
                    obj.validate(replacing=False)
                    match.removal[key].update(range(start, start + len(sequence)))


def _plan_streams(content, matches):
    removals = defaultdict(set)
    for match in matches:
        _duplicates(content, match)
        for key, indices in match.removal.items():
            if removals[key] & indices:
                # Two distinct hits cannot independently replace the same glyph.
                raise ValueError("overlapping_text_matches")
            removals[key].update(indices)

    changes = defaultdict(list)
    originals = {}
    for key, indices in removals.items():
        obj = content.objects[key]
        stream, start, end, operator = _span(obj.handle)
        if stream not in originals:
            originals[stream] = _read_bytes(_get_stream, content.page, stream)
        original = originals[stream]
        if not 0 <= start < end <= len(original):
            raise ValueError("text_source_span_unsupported")
        changes[stream].append((start, end, rewrite(original[start:end], operator,
                                                   obj.encoded_codes(), indices)))

    updated = {}
    for stream, updates in changes.items():
        original, limit = originals[stream], len(originals[stream])
        chunks = []
        for start, end, rewritten in sorted(updates, reverse=True):
            if end > limit:
                raise ValueError("overlapping_text_source_spans")
            chunks.extend((original[end:limit], rewritten))
            limit = start
        updated[stream] = b"".join((original[:limit], *reversed(chunks)))
    return updated


def _apply_streams(page, updates):
    for stream, data in updates.items():
        if not _set_stream(page, stream, data, len(data)):
            raise ValueError("page_content_update_failed")


def _string_matches(content, old, new, *, count, match_case, whole_word, area):
    if count == 0:
        return
    accepted = 0
    with closing(_find(content.text, old, match_case, whole_word)) as hits:
        for indexes in hits:
            lines = list(content.lines(indexes))
            if not lines:
                continue
            chars = [char for line in lines for char in line]
            if area is not None and not _contains(area, _union(char.box for char in chars)):
                continue
            if len(lines) != 1:
                if any(_copy_style(char.obj, None) & _STYLE_VERTICAL for char in chars):
                    raise ValueError("vertical_text_unsupported")
                raise ValueError("match_spans_lines")
            accepted += 1
            if accepted > MAX_MATCHES:
                raise ValueError("too_many_matches")
            yield _match(content, chars, content.text.get_text_range(indexes.start, len(indexes)), new)
            if accepted == count:
                return


def _area_matches(content, box):
    line_count = 0
    for line in content.lines(range(content.text.count_chars())):
        selected = []
        for char in line:
            if _contains(box, char.box):
                selected.append(char)
            elif selected:
                line_count += 1
                if line_count > MAX_MATCHES:
                    raise ValueError("too_many_matches")
                yield _match(content, selected, "".join(char.text for char in selected), "")
                selected = []
        if selected:
            line_count += 1
            if line_count > MAX_MATCHES:
                raise ValueError("too_many_matches")
            yield _match(content, selected, "".join(char.text for char in selected), "")
