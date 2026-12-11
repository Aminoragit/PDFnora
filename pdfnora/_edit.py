# SPDX-License-Identifier: Apache-2.0
"""Editing on PDFium: page structure, merging, annotations, text and images.

Every position is in visible-page top-left points, the coordinates extraction
returns (``Block.rect``, ``Page.get_text("words")``), so an extracted box can be
highlighted or covered directly, also on rotated pages. Edits change only the
open in-memory document; ``Document.save`` and ``Document.tobytes`` write it.
Callers hold the PDFium lock (``serialized``).
"""
from __future__ import annotations

import ctypes
import io
from contextlib import closing
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from ._engine import PdfiumError, pdfium, pdfium_raw as raw
from .paper_columnfix import Box, multiply, visible_matrix

Matrix = tuple

_SUBTYPE_NAMES = ("unknown", "text", "link", "freetext", "line", "square", "circle", "polygon",
                  "polyline", "highlight", "underline", "squiggly", "strikeout", "stamp", "caret",
                  "ink", "popup", "fileattachment", "sound", "movie", "widget", "screen",
                  "printermark", "trapnet", "watermark", "threed", "richmedia", "xfawidget", "redact")
_MARKUP = {"highlight": raw.FPDF_ANNOT_HIGHLIGHT, "underline": raw.FPDF_ANNOT_UNDERLINE,
           "strikeout": raw.FPDF_ANNOT_STRIKEOUT, "squiggly": raw.FPDF_ANNOT_SQUIGGLY}
_STANDARD_FONT = b"Helvetica"
MAX_TEXT_CHARS = 100_000
MAX_POINTS = 100_000


class EmbeddedFonts:
    """Fonts added by insert_text, owned by the current PDFium document."""

    def __init__(self):
        self._fonts = {}
        self.has_new_fonts = False

    def get(self, pdf, filename):
        data = Path(filename).read_bytes()
        key = sha256(data).digest()
        if key not in self._fonts:
            buffer = (ctypes.c_uint8 * len(data)).from_buffer_copy(data)
            font = raw.FPDFText_LoadFont(pdf.raw, buffer, len(data), raw.FPDF_FONT_TRUETYPE, True)
            if not font:
                raise ValueError("font_load_failed")
            owned = pdfium.PdfFont(font, parent=pdf, needs_free=True)
            pdf._add_kid(owned)
            self._fonts[key] = (font, owned)
            self.has_new_fonts = True
        return self._fonts[key][0]

    def for_copy(self, source, destination):
        """Keep the same font resources when staging edits on a full PDFium copy."""
        result = EmbeddedFonts()
        if not self._fonts:
            return result
        pending = {ctypes.cast(font, ctypes.c_void_p).value: key
                   for key, (font, _) in self._fonts.items()}
        for page_number in range(len(source)):
            try:
                source_page = source[page_number]
            except PdfiumError:
                continue
            with closing(source_page) as page:
                matches = []
                for index in range(raw.FPDFPage_CountObjects(page.raw)):
                    obj = raw.FPDFPage_GetObject(page.raw, index)
                    font = raw.FPDFTextObj_GetFont(obj)
                    key = pending.get(ctypes.cast(font, ctypes.c_void_p).value)
                    if key is not None:
                        matches.append((index, key))
            if not matches:
                continue
            # Before editing, the copy has the same page content and resources.
            try:
                destination_page = destination[page_number]
            except PdfiumError:
                continue
            with closing(destination_page) as page:
                for index, key in matches:
                    if key in result._fonts:
                        continue
                    obj = raw.FPDFPage_GetObject(page.raw, index)
                    font = raw.FPDFTextObj_GetFont(obj)
                    holder = raw.FPDFPageObj_CreateTextObj(destination.raw, font, 1)
                    if not holder:
                        continue
                    # A detached text object retains the borrowed font without
                    # adding it to the page or producing an extra font stream.
                    owned = pdfium.PdfObject(holder, pdf=destination, tracked=True)
                    destination._add_kid(owned)
                    result._fonts[key] = (raw.FPDFTextObj_GetFont(holder), owned)
            if len(result._fonts) == len(self._fonts):
                break
        return result

    def clear(self) -> None:
        # PdfDocument closes the registered children when the native handle closes.
        self._fonts.clear()


@dataclass(frozen=True)
class Annotation:
    """One annotation of a page, as ``Page.annots()`` reports it.

    ``index`` is its position on the page (for ``Page.delete_annot``), ``type`` the
    lowercase PDF subtype ("highlight", "text", "square", ...), ``rect`` its visible
    top-left box in points and ``content`` its comment text.
    """

    index: int
    type: str
    rect: Box
    content: str


def _inverse(matrix: Matrix) -> Matrix:
    a, b, c, d, e, f = matrix
    det = a * d - b * c
    ia, ib, ic, id_ = d / det, -b / det, -c / det, a / det
    return (ia, ib, ic, id_, -(ia * e + ic * f), -(ib * e + id_ * f))


def _apply(matrix: Matrix, x: float, y: float) -> tuple[float, float]:
    a, b, c, d, e, f = matrix
    return a * x + c * y + e, b * x + d * y + f


def _number(value, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value \
            or value in (float("inf"), float("-inf")):
        raise ValueError(f"invalid_{name}")
    return float(value)


def _box(value) -> tuple[float, float, float, float]:
    """``(x0, y0, x1, y1)`` from a Box or a 4-sequence; empty or reversed boxes fail."""
    if isinstance(value, Box):
        value = (value.x0, value.y0, value.x1, value.y1)
    try:
        x0, y0, x1, y1 = (_number(v, "rect") for v in value)
    except (TypeError, ValueError):
        raise ValueError("invalid_rect") from None
    if not (x1 > x0 and y1 > y0):
        raise ValueError("invalid_rect")
    return x0, y0, x1, y1


def _point(value) -> tuple[float, float]:
    try:
        x, y = (_number(v, "point") for v in value)
    except (TypeError, ValueError):
        raise ValueError("invalid_point") from None
    return x, y


def _boxes(value) -> list[tuple[float, float, float, float]]:
    """One box, or several (for example the word boxes of a phrase)."""
    if isinstance(value, Box) or (isinstance(value, (tuple, list)) and len(value) == 4
                                  and all(isinstance(v, (int, float)) for v in value)):
        return [_box(value)]
    boxes = [_box(v) for v in value]
    if not boxes or len(boxes) > MAX_POINTS // 4:
        raise ValueError("invalid_rect")
    return boxes


def _color(value, name: str = "color") -> tuple[int, int, int] | None:
    if value is None:
        return None
    try:
        parts = tuple(_number(v, name) for v in value)
    except (TypeError, ValueError):
        raise ValueError(f"invalid_{name}") from None
    if len(parts) != 3 or not all(0 <= v <= 1 for v in parts):
        raise ValueError(f"invalid_{name}")
    return tuple(round(v * 255) for v in parts)


def _wide(text: str):
    """PDFium FPDF_WIDESTRING for ``text``; keep the returned buffer alive during the call."""
    data = (text + "\x00").encode("utf-16-le")
    buffer = ctypes.create_string_buffer(data, len(data))
    return buffer, ctypes.cast(buffer, raw.FPDF_WIDESTRING)


def _text(value, name: str = "text") -> str:
    if not isinstance(value, str) or len(value) > MAX_TEXT_CHARS or "\x00" in value:
        raise ValueError(f"invalid_{name}")
    return value


class _Geometry:
    """Visible top-left points <-> native PDF space of one loaded page."""

    def __init__(self, page):
        self.visible = visible_matrix(page)
        self.native = _inverse(self.visible)

    def point(self, x: float, y: float) -> tuple[float, float]:
        return _apply(self.native, x, y)

    def corners(self, box) -> list[tuple[float, float]]:
        x0, y0, x1, y1 = box
        # Upper-left, upper-right, lower-left, lower-right as seen: QuadPoints order.
        return [self.point(x0, y0), self.point(x1, y0), self.point(x0, y1), self.point(x1, y1)]

    def object_matrix(self, visible: Matrix) -> Matrix:
        """Native matrix of an object placed by ``visible`` (object space -> visible)."""
        return multiply(visible, self.native)

    def visible_box(self, left: float, bottom: float, right: float, top: float) -> Box:
        points = [_apply(self.visible, x, y) for x in (left, right) for y in (bottom, top)]
        return Box(min(p[0] for p in points), min(p[1] for p in points),
                   max(p[0] for p in points), max(p[1] for p in points))


def _native_rect(points) -> object:
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return raw.FS_RECTF(left=min(xs), top=max(ys), right=max(xs), bottom=min(ys))


def _generate_appearances(page) -> None:
    """Have PDFium write appearance streams for annotations that have none.

    PDFium builds them when it lists a page's annotations for rendering, into the
    document itself, so saved files show the annotations in every viewer.
    """
    bitmap = raw.FPDFBitmap_Create(1, 1, 0)
    if not bitmap:
        raise MemoryError("bitmap_allocation_failed")
    try:
        raw.FPDF_RenderPageBitmap(bitmap, page.raw, 0, 0, 1, 1, 0, raw.FPDF_ANNOT)
    finally:
        raw.FPDFBitmap_Destroy(bitmap)


def _new_annotation(page, subtype: int, *, color, content: str, opacity: float = 1.0,
                    interior=None, width: float | None = None, configure=None) -> int:
    content = _text(content, "content")
    opacity = _number(opacity, "opacity")
    if not 0 <= opacity <= 1:
        raise ValueError("invalid_opacity")
    annot = raw.FPDFPage_CreateAnnot(page.raw, subtype)
    if not annot:
        raise ValueError("annotation_create_failed")
    try:
        index = raw.FPDFPage_GetAnnotIndex(page.raw, annot)
        try:
            configure(annot)
            if color is not None and not raw.FPDFAnnot_SetColor(
                    annot, raw.FPDFANNOT_COLORTYPE_Color, *color, round(opacity * 255)):
                raise ValueError("annotation_color_failed")
            if interior is not None and not raw.FPDFAnnot_SetColor(
                    annot, raw.FPDFANNOT_COLORTYPE_InteriorColor, *interior, round(opacity * 255)):
                raise ValueError("annotation_color_failed")
            if width is not None and not raw.FPDFAnnot_SetBorder(annot, 0.0, 0.0, width):
                raise ValueError("annotation_border_failed")
            if content:
                _buffer, value = _wide(content)
                if not raw.FPDFAnnot_SetStringValue(annot, b"Contents", value):
                    raise ValueError("annotation_content_failed")
            raw.FPDFAnnot_SetFlags(annot, raw.FPDF_ANNOT_FLAG_PRINT)
        except BaseException:
            raw.FPDFPage_CloseAnnot(annot)
            annot = None
            raw.FPDFPage_RemoveAnnot(page.raw, index)
            raise
    finally:
        if annot is not None:
            raw.FPDFPage_CloseAnnot(annot)
    _generate_appearances(page)
    return index


def add_markup(page, kind: str, rects, *, color, content: str, opacity: float) -> int:
    """Highlight, underline, strike out or squiggle the text inside ``rects``."""
    geometry = _Geometry(page)
    boxes = _boxes(rects)
    color = _color(color)
    corners = [geometry.corners(box) for box in boxes]

    def configure(annot):
        for quad in corners:
            (x1, y1), (x2, y2), (x3, y3), (x4, y4) = quad
            points = raw.FS_QUADPOINTSF(x1, y1, x2, y2, x3, y3, x4, y4)
            if not raw.FPDFAnnot_AppendAttachmentPoints(annot, points):
                raise ValueError("annotation_points_failed")
        if not raw.FPDFAnnot_SetRect(annot, _native_rect([p for q in corners for p in q])):
            raise ValueError("annotation_rect_failed")

    return _new_annotation(page, _MARKUP[kind], color=color, content=content, opacity=opacity,
                           configure=configure)


def add_shape(page, kind: str, rect, *, color, fill, width: float, content: str,
              opacity: float) -> int:
    """A rectangle (``square``) or ellipse (``circle``) annotation filling ``rect``."""
    geometry = _Geometry(page)
    box = _box(rect)
    width = _number(width, "width")
    if not 0 <= width <= 100:
        raise ValueError("invalid_width")
    subtype = raw.FPDF_ANNOT_SQUARE if kind == "square" else raw.FPDF_ANNOT_CIRCLE

    def configure(annot):
        if not raw.FPDFAnnot_SetRect(annot, _native_rect(geometry.corners(box))):
            raise ValueError("annotation_rect_failed")

    return _new_annotation(page, subtype, color=_color(color), content=content, opacity=opacity,
                           interior=_color(fill, "fill"), width=width, configure=configure)


def add_ink(page, strokes, *, color, width: float, content: str, opacity: float) -> int:
    """Freehand lines; ``strokes`` is a list of point lists."""
    geometry = _Geometry(page)
    width = _number(width, "width")
    if not 0 < width <= 100:
        raise ValueError("invalid_width")
    try:
        paths = [[geometry.point(*_point(p)) for p in stroke] for stroke in strokes]
    except TypeError:
        raise ValueError("invalid_point") from None
    if (not paths or any(len(path) < 2 for path in paths)
            or sum(len(path) for path in paths) > MAX_POINTS):
        raise ValueError("invalid_point")

    def configure(annot):
        for path in paths:
            points = (raw.FS_POINTF * len(path))(*(raw.FS_POINTF(x, y) for x, y in path))
            if raw.FPDFAnnot_AddInkStroke(annot, points, len(path)) < 0:
                raise ValueError("annotation_points_failed")
        reach = width / 2
        xs = [x for path in paths for x, _ in path]
        ys = [y for path in paths for _, y in path]
        rect = raw.FS_RECTF(left=min(xs) - reach, top=max(ys) + reach,
                            right=max(xs) + reach, bottom=min(ys) - reach)
        if not raw.FPDFAnnot_SetRect(annot, rect):
            raise ValueError("annotation_rect_failed")

    return _new_annotation(page, raw.FPDF_ANNOT_INK, color=_color(color), content=content,
                           opacity=opacity, width=width, configure=configure)


def add_note(page, point, text: str, *, color, opacity: float) -> int:
    """A sticky note (``text`` annotation) whose icon's top-left corner is ``point``."""
    geometry = _Geometry(page)
    x, y = _point(point)
    if not _text(text):
        raise ValueError("invalid_text")

    def configure(annot):
        if not raw.FPDFAnnot_SetRect(annot, _native_rect(geometry.corners((x, y, x + 20, y + 20)))):
            raise ValueError("annotation_rect_failed")

    return _new_annotation(page, raw.FPDF_ANNOT_TEXT, color=_color(color), content=text,
                           opacity=opacity, configure=configure)


def annotations(page) -> list[Annotation]:
    geometry = _Geometry(page)
    found = []
    for index in range(raw.FPDFPage_GetAnnotCount(page.raw)):
        annot = raw.FPDFPage_GetAnnot(page.raw, index)
        if not annot:
            continue
        try:
            subtype = raw.FPDFAnnot_GetSubtype(annot)
            name = _SUBTYPE_NAMES[subtype] if 0 <= subtype < len(_SUBTYPE_NAMES) else "unknown"
            rect = raw.FS_RECTF()
            box = (geometry.visible_box(rect.left, rect.bottom, rect.right, rect.top)
                   if raw.FPDFAnnot_GetRect(annot, rect) else Box(0.0, 0.0, 0.0, 0.0))
            size = raw.FPDFAnnot_GetStringValue(annot, b"Contents", None, 0)
            content = ""
            if size > 2:
                buffer = ctypes.create_string_buffer(size)
                raw.FPDFAnnot_GetStringValue(annot, b"Contents", ctypes.cast(
                    buffer, ctypes.POINTER(raw.FPDF_WCHAR)), size)
                content = buffer.raw[:size - 2].decode("utf-16-le", errors="replace")
        finally:
            raw.FPDFPage_CloseAnnot(annot)
        found.append(Annotation(index, name, box, content))
    return found


def delete_annotation(page, index: int) -> None:
    if isinstance(index, bool) or not isinstance(index, int):
        raise TypeError("annotation_index_must_be_integer")
    count = raw.FPDFPage_GetAnnotCount(page.raw)
    if index < 0:
        index += count
    if not 0 <= index < count or not raw.FPDFPage_RemoveAnnot(page.raw, index):
        raise IndexError("annotation_index_out_of_range")


def insert_text(pdf, page, fonts: EmbeddedFonts, point, text: str, *, fontsize: float,
                fontfile, color) -> None:
    """Text at baseline ``point``, upright as seen; one line per ``\\n``.

    Without ``fontfile`` the standard Helvetica (Latin-1 text) is used; any other
    script needs a TrueType/OpenType file, shared by all insertions in the document.
    """
    x, y = _point(point)
    text = _text(text)
    fontsize = _number(fontsize, "fontsize")
    if not 0 < fontsize <= 1000:
        raise ValueError("invalid_fontsize")
    color = _color(color) or (0, 0, 0)
    font = None
    if fontfile is None:
        try:
            text.encode("cp1252")
        except UnicodeEncodeError:
            raise ValueError("fontfile_required_for_text") from None
    else:
        text.encode("utf-16-le")  # Reject invalid Unicode before modifying the page.
        font = fonts.get(pdf, fontfile)
    geometry = _Geometry(page)
    inserted = []
    try:
        for number, line in enumerate(text.split("\n")):
            if not line:
                continue
            obj = (raw.FPDFPageObj_NewTextObj(pdf.raw, _STANDARD_FONT, fontsize) if font is None
                   else raw.FPDFPageObj_CreateTextObj(pdf.raw, font, fontsize))
            if not obj:
                raise ValueError("text_object_failed")
            try:
                _buffer, value = _wide(line)
                baseline = y + number * fontsize * 1.2
                if (not raw.FPDFText_SetText(obj, value)
                        or not raw.FPDFPageObj_SetFillColor(obj, *color, 255)):
                    raise ValueError("text_object_failed")
                raw.FPDFPageObj_Transform(obj, *geometry.object_matrix((1, 0, 0, -1, x, baseline)))
            except BaseException:
                raw.FPDFPageObj_Destroy(obj)
                raise
            # PDFium consumes the object even when insertion fails.
            if not raw.FPDFPage_InsertObject(page.raw, obj):
                raise ValueError("text_object_failed")
            inserted.append(obj)
        if not raw.FPDFPage_GenerateContent(page.raw):
            raise ValueError("page_content_update_failed")
    except BaseException:
        for obj in reversed(inserted):
            if raw.FPDFPage_RemoveObject(page.raw, obj):
                raw.FPDFPageObj_Destroy(obj)
        raise


def insert_image(pdf, page, rect, data: bytes, settings) -> None:
    """An image stretched over ``rect``; JPEG data is embedded without re-encoding."""
    from PIL import Image

    x0, y0, x1, y1 = _box(rect)
    geometry = _Geometry(page)
    image = pdfium.PdfImage.new(pdf)
    try:
        if data[:3] == b"\xff\xd8\xff":
            image.load_jpeg(io.BytesIO(data), pages=[page], inline=True)
        else:
            with Image.open(io.BytesIO(data)) as source:
                if source.width * source.height > settings.max_image_pixels:
                    raise ValueError("image_pixel_limit_exceeded")
                mode = "RGBA" if "A" in source.getbands() or "transparency" in source.info else "RGB"
                converted = source.convert(mode)
            bitmap = pdfium.PdfBitmap.from_pil(converted)
            try:
                image.set_bitmap(bitmap, pages=[page])
            finally:
                bitmap.close()
        width, height = x1 - x0, y1 - y0
        image.set_matrix(pdfium.PdfMatrix(*geometry.object_matrix((width, 0, 0, -height, x0, y1))))
    except BaseException:
        image.close()
        raise
    page.insert_obj(image)
    page.gen_content()
