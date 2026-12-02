# SPDX-License-Identifier: Apache-2.0
"""Small document/page facade. Native handles stay private and are closed eagerly."""
from __future__ import annotations

import ctypes
import io
import os
import tempfile
from dataclasses import replace
from pathlib import Path
from typing import Iterable, Iterator

from . import _edit, _text_edit
from ._edit import Annotation
from ._engine import PdfiumError, pdfium_raw
from ._text_edit import Replacement

from ._lock import serialized
from .extraction import (
    PNG_COMPRESS_LEVEL, DocumentResult, PageResult, Table, extract_document, extract_page,
    page_glyphs, page_tables, render_page, pixel_size, bbox_pixels,
)
from .paper_columnfix import (
    Box, PdfSource, Settings, PageLoader, open_pdf,
    page_size, read_source,
)

_METADATA_KEYS = {"Title": "title", "Author": "author", "Subject": "subject",
                  "Keywords": "keywords", "Creator": "creator", "Producer": "producer",
                  "CreationDate": "creationDate", "ModDate": "modDate"}


def _image_format(extension: str) -> str:
    from PIL import Image  # Only renders need Pillow; text extraction never loads it.

    image_format = Image.registered_extensions().get("." + extension.lower().lstrip("."))
    if image_format is None or image_format not in Image.SAVE:
        raise ValueError("unsupported_image_format")
    return image_format


class Pixmap:
    """Detached PIL image with a familiar save/tobytes/width/height interface."""

    def __init__(self, image):
        self._image = image
        self.width, self.height = image.size

    def tobytes(self, output: str = "png") -> bytes:
        """Encode as ``output`` ("png", "jpg", "webp", ...)."""
        if self._image is None:
            raise ValueError("pixmap_closed")
        image_format = _image_format(output)
        options = {"compress_level": PNG_COMPRESS_LEVEL} if image_format == "PNG" else {}
        with io.BytesIO() as buffer:
            self._image.save(buffer, format=image_format, **options)
            return buffer.getvalue()

    def save(self, filename: str | Path) -> None:
        """Save in the format of the file extension; an existing target is never overwritten."""
        target = Path(filename)
        # Encode first so an unsupported format never leaves an empty file behind.
        data = self.tobytes(target.suffix)
        with target.open("xb") as stream:
            stream.write(data)

    def to_pil(self):
        """Return a caller-owned copy, valid even after this Pixmap is closed."""
        if self._image is None:
            raise ValueError("pixmap_closed")
        return self._image.copy()

    def close(self) -> None:
        if self._image is not None:
            self._image.close()
            self._image = None

    def __enter__(self) -> Pixmap:
        if self._image is None:
            raise ValueError("pixmap_closed")
        return self

    def __exit__(self, *_args) -> None:
        self.close()


class TableList(tuple):
    """What ``Page.find_tables()`` returns: the tables, as a tuple, and ``warnings``.

    No tables and no warnings: the page has no tables. A warning means some or all
    of them were not extracted: ``vector_graphics_too_complex_for_tables``,
    ``text_too_complex_for_tables``, ``partially_clipped_table_not_extracted``,
    ``rotated_tables_not_extracted``, ``text_direction_tables_not_extracted`` or
    ``table_detection_failed``.
    """

    warnings: tuple[str, ...]

    def __new__(cls, tables: Iterable[Table] = (), warnings: Iterable[str] = ()):
        result = super().__new__(cls, tables)
        result.warnings = tuple(warnings)
        return result

    def __repr__(self) -> str:
        return f"TableList({list(self)!r}, warnings={self.warnings!r})"


class Page:
    """Lightweight zero-based page reference; it does not hold a native page handle.

    Calls on one Page object share their work: glyphs are read once, and the text,
    words and tables of the page are found once, whatever the order of the calls.
    An edit of the document discards that shared work; after pages are added,
    removed or moved, earlier Page objects raise ``page_reference_stale``.
    """

    def __init__(self, document: Document, number: int):
        self._document = document
        self._number = number
        self._memo: dict = {}  # see extraction.extract_page; cleared when the document is edited
        self._epoch, self._layout_epoch = document._epoch, document._layout_epoch

    @property
    def number(self) -> int:
        """Read-only zero-based index; load another Page to select a new index."""
        return self._number

    def _sync(self) -> None:
        document = self._document
        document._ensure_open()
        if self._layout_epoch != document._layout_epoch:
            raise ValueError("page_reference_stale")
        if self._epoch != document._epoch:
            self._memo.clear()
            self._epoch = document._epoch

    def _size_and_rotation(self) -> tuple[Box, int]:
        self._sync()
        known = self._memo.get("geometry")
        if known is None:
            page = self._document._load(self.number, text_only=True)
            try:
                width, height = page_size(page)
                known = self._memo["geometry"] = (Box(0, 0, width, height), page.get_rotation())
            finally:
                page.close()
        return known

    @property
    @serialized
    def rect(self) -> Box:
        return self._size_and_rotation()[0]

    @property
    @serialized
    def rotation(self) -> int:
        return self._size_and_rotation()[1]

    @serialized
    def extract(self, *, dpi: int = 96) -> PageResult:
        self._sync()
        # Validate before dictionary lookup: 96.0 must not alias a cached 96.
        pixel_size((1.0, 1.0), dpi, self._document.settings, enforce_limit=False)
        results = self._memo.setdefault("results", {})
        if dpi not in results:
            if results:
                # This API never renders/exports assets. Its DPI affects only
                # pixel boxes; all source points, content and diagnostics stay.
                source = next(iter(results.values()))
                size = pixel_size((source.width, source.height), dpi, self._document.settings,
                                  enforce_limit=False)
                results[dpi] = replace(source, width_px=size[0], height_px=size[1],
                    blocks=tuple(replace(block, bbox=bbox_pixels(block.rect, dpi, size))
                                 for block in source.blocks))
            else:
                results[dpi] = extract_page(self._document, self.number, dpi, memo=self._memo)
        result = results[dpi]
        if result.diagnostics.kind != 'unreadable':
            self._memo.setdefault('geometry', (Box(0, 0, result.width, result.height), result.rotation))
        return result

    def get_text(self, option: str = "text") -> str | dict | list[tuple]:
        """Text in reading order.

        ``option`` is "text", "markdown", "dict" (a ``PageResult`` dict), or the
        PyMuPDF-style tuple lists "blocks" ``(x0, y0, x1, y1, text, block_no,
        block_type)`` and "words" ``(x0, y0, x1, y1, word, block_no, line_no,
        word_no)``. Coordinates are visible-page top-left points. "raw" is the
        page's text in content order without any layout analysis (fastest; the
        same terms as PyMuPDF's unsorted ``get_text()``).
        """
        if option == "words":
            return self._words()
        if option == "raw":
            return self._raw_text()
        if option not in ("text", "markdown", "dict", "blocks"):
            raise ValueError("invalid_text_format")
        result = self.extract()
        if option == "blocks":
            return [(b.rect.x0, b.rect.y0, b.rect.x1, b.rect.y1, b.content, number,
                     1 if b.type == "image" else 0) for number, b in enumerate(result.blocks)]
        if option == "dict":
            return result.to_dict()
        return result.markdown if option == "markdown" else result.text

    @serialized
    def _raw_text(self) -> str:
        from ._fast_text import page_text
        from .paper_columnfix import _load_page
        self._sync()
        try:
            page = _load_page(self._document._pdf, self.number, True)
        except PdfiumError:
            raise ValueError("page_load_failed") from None
        try:
            return page_text(page, self._document.settings)
        finally:
            page.close()

    @serialized
    def _words(self) -> list[tuple]:
        # Every visible glyph, table cells included, in the page's reading order.
        self._sync()
        words = self._memo.get("words")
        if words is None:
            from ._ocr_tables import ordered_words
            # Resolve the same block/cell ownership once, regardless of which
            # API is requested first. A separate text-only layout can neither
            # see table rules nor know which overlapping glyphs were excluded.
            result = self.extract()
            if result.diagnostics.kind == 'unreadable':
                raise ValueError('page_load_failed')
            words = self._memo['words'] = ordered_words(result, self._memo.get('word_source_lines', ()), self._memo)
        return list(words)

    @serialized
    def find_tables(self, *, strict: bool = False) -> TableList:
        """The page's tables; ``warnings`` on the result tell when some were not extracted.

        With ``strict=True`` such a page raises ``ValueError`` with the first warning
        instead, so "no tables" always means none were found.
        """
        self._sync()
        detected = self._memo.get("tables")
        needs_ocr = self._document.settings.ocr == "force" or "ocr_lines" in self._memo
        if detected is None:
            page = self._document._load(self.number)
            try:
                detected = page_tables(page, self._document.settings, self._memo)
                from ._form_diagnostics import full_xfa
                if (self._document.settings.ocr != "off" and not needs_ocr
                        and not full_xfa(self._document._pdf)):
                    from ._ocr import needs_full_page
                    needs_ocr = needs_full_page(page, self._document.settings, self._memo,
                                                page_glyphs(page, self._document.settings, self._memo)[0])
            finally:
                page.close()
        tables, warnings, _used = detected
        if needs_ocr:
            result = self.extract()
            tables = self._memo.get("extracted_tables", tables)
            warnings = (*self._memo.get("extracted_table_warnings", warnings), *(w for w in
                result.diagnostics.warnings if w in ("ocr_failed", "ocr_unavailable", "ocr_timeout")))
        probe_warning = self._memo.get('ocr_probe_warning')
        if probe_warning and probe_warning not in warnings:
            warnings = (*warnings, probe_warning)
        if strict and warnings:
            raise ValueError(warnings[0])
        return TableList(tables, warnings)

    @serialized
    def get_pixmap(self, *, dpi: int = 96) -> Pixmap:
        self._sync()
        page = self._document._load(self.number)
        try:
            return Pixmap(render_page(page, dpi, self._document.settings))
        finally:
            page.close()

    # Editing. Positions are visible top-left points, as in Block.rect and
    # get_text("words"); colors are (r, g, b) in 0..1. Save with Document.save.

    def _edit(self, function):
        self._sync()
        document = self._document
        page = document._pdf[self.number]  # the document itself, never the flattened copy
        try:
            result = function(page)
        finally:
            page.close()
            document._changed()
            self._epoch = document._epoch
            self._memo.clear()
        return result

    def _edit_document(self, function):
        self._sync()
        updated = self._document._edit_document((self.number,), function)
        self._sync()
        return updated.get(self.number, ([], 0))

    @serialized
    def search_for(self, text: str, *, match_case: bool = False,
                   whole_word: bool = False) -> list[Box]:
        """Find existing page text and return one visible-page box per matching line."""
        self._sync()
        return _text_edit.search(self._document._pdf, self.number, text, match_case=match_case,
                                 whole_word=whole_word)

    @serialized
    def replace_text(self, old: str, new: str, *, count: int | None = None,
                     match_case: bool = True, whole_word: bool = False, area: Box | None = None,
                     fit: str = "squeeze", align: str = "start", fontfile=None) -> list[Replacement]:
        """Replace existing text on this page. An optional area limits the search."""
        options = _text_edit.replace_options(old, new, count=count, match_case=match_case,
                                             whole_word=whole_word, area=area, fit=fit,
                                             align=align, fontfile=fontfile)
        return self._edit_document(
            lambda pdf, index: _text_edit.edit_page(pdf, index, options=options))[0]

    @serialized
    def delete_text(self, target: str | Box, *, match_case: bool = True,
                    whole_word: bool = False) -> int:
        """Erase occurrences of a string or glyphs inside a visible-page box."""
        target = _text_edit.delete_target(target)
        return self._edit_document(
            lambda pdf, index: _text_edit.edit_page(pdf, index, target=target,
                                                    match_case=match_case, whole_word=whole_word))[1]

    @serialized
    def set_rotation(self, rotation: int) -> None:
        """Set the page's /Rotate to 0, 90, 180 or 270 degrees (clockwise)."""
        if isinstance(rotation, bool) or rotation not in (0, 90, 180, 270):
            raise ValueError("invalid_rotation")
        self._edit(lambda page: pdfium_raw.FPDFPage_SetRotation(page.raw, rotation // 90))

    @serialized
    def insert_text(self, point, text: str, *, fontsize: float = 11, fontfile=None,
                    color=(0, 0, 0)) -> None:
        """Write ``text`` with its first baseline starting at ``point``; a newline breaks lines.

        Latin-1 text uses the standard Helvetica font. Other scripts (Korean, for
        example) need ``fontfile``, a TrueType/OpenType file. Insertions within the
        document share the embedded font. Saving can subset eligible new fonts.
        """
        document = self._document
        self._edit(lambda page: _edit.insert_text(document._pdf, page, document._fonts,
                                                  point, text, fontsize=fontsize,
                                                  fontfile=fontfile, color=color))

    @serialized
    def insert_image(self, rect, *, filename=None, stream: bytes | None = None) -> None:
        """Place an image (file path or encoded bytes) stretched over ``rect``."""
        if (filename is None) == (stream is None):
            raise TypeError("pass_exactly_one_of_filename_or_stream")
        data = Path(filename).read_bytes() if filename is not None else bytes(stream)
        document = self._document
        self._edit(lambda page: _edit.insert_image(document._pdf, page, rect, data,
                                                   document.settings))

    def _markup(self, kind, rects, color, content, opacity) -> int:
        return self._edit(lambda page: _edit.add_markup(page, kind, rects, color=color,
                                                        content=content, opacity=opacity))

    @serialized
    def add_highlight_annot(self, rects, *, color=(1, 1, 0), content: str = "",
                            opacity: float = 1.0) -> int:
        """Highlight one box or several (the word boxes of a phrase); returns its index."""
        return self._markup("highlight", rects, color, content, opacity)

    @serialized
    def add_underline_annot(self, rects, *, color=(0, 0, 1), content: str = "",
                            opacity: float = 1.0) -> int:
        return self._markup("underline", rects, color, content, opacity)

    @serialized
    def add_strikeout_annot(self, rects, *, color=(1, 0, 0), content: str = "",
                            opacity: float = 1.0) -> int:
        return self._markup("strikeout", rects, color, content, opacity)

    @serialized
    def add_squiggly_annot(self, rects, *, color=(1, 0, 0), content: str = "",
                           opacity: float = 1.0) -> int:
        return self._markup("squiggly", rects, color, content, opacity)

    @serialized
    def add_rect_annot(self, rect, *, color=(1, 0, 0), fill=None, width: float = 1,
                       content: str = "", opacity: float = 1.0) -> int:
        """A rectangle; ``fill`` is the interior color (None: transparent)."""
        return self._edit(lambda page: _edit.add_shape(page, "square", rect, color=color, fill=fill,
                                                       width=width, content=content, opacity=opacity))

    @serialized
    def add_circle_annot(self, rect, *, color=(1, 0, 0), fill=None, width: float = 1,
                         content: str = "", opacity: float = 1.0) -> int:
        """An ellipse inscribed in ``rect``."""
        return self._edit(lambda page: _edit.add_shape(page, "circle", rect, color=color, fill=fill,
                                                       width=width, content=content, opacity=opacity))

    @serialized
    def add_ink_annot(self, strokes, *, color=(0, 0, 1), width: float = 1, content: str = "",
                      opacity: float = 1.0) -> int:
        """Freehand lines: ``strokes`` is a list of point lists ``[[(x, y), ...], ...]``."""
        return self._edit(lambda page: _edit.add_ink(page, strokes, color=color, width=width,
                                                     content=content, opacity=opacity))

    @serialized
    def add_text_annot(self, point, text: str, *, color=(1, 1, 0), opacity: float = 1.0) -> int:
        """A sticky note at ``point`` whose pop-up shows ``text``."""
        return self._edit(lambda page: _edit.add_note(page, point, text, color=color,
                                                      opacity=opacity))

    @serialized
    def annots(self) -> list[Annotation]:
        """The page's annotations: index, type, visible rect and content."""
        self._sync()
        page = self._document._pdf[self.number]
        try:
            return _edit.annotations(page)
        finally:
            page.close()

    @serialized
    def delete_annot(self, index: int) -> None:
        """Remove the annotation at ``index`` (as ``annots()`` numbers them)."""
        self._edit(lambda page: _edit.delete_annotation(page, index))


class Document:
    """Local PDF. Use a context manager to release resources promptly.

    ``source`` is a local path, PDF bytes or a readable binary stream. Calls into
    PDFium are serialized process-wide, so sharing this package across threads is
    safe but not parallel; use processes for throughput.

    Edits (pages, merging, annotations, text, images) change only this open copy;
    the input is never modified. Write the result with ``save`` or ``tobytes``.
    """

    @serialized
    def __init__(self, source: PdfSource, *, password: str = "", settings: Settings | None = None):
        self._closed = True
        self._epoch = self._layout_epoch = 0
        self._origin = self._snapshot = None
        self._imports: list = []  # sources of insert_pdf, alive as long as this document
        self._fonts = _edit.EmbeddedFonts()
        self._settings = settings or Settings()
        source = read_source(source, self.settings)
        if isinstance(source, Path):
            source = source.resolve()
        self.name = str(source) if isinstance(source, Path) else ""
        self._pdf = open_pdf(source, self.settings, password)
        # Kept for worker processes, which open their own copy (extract(workers=...)).
        self._source, self._password = source, password
        self._loader = PageLoader(self._pdf, self._current_source, password, self.settings)
        self._closed = False

    @property
    def _source(self):
        """The input, or after edits the current state as PDF bytes (one copy per edit)."""
        if self._epoch and self._origin is not None:
            if self._snapshot is None or self._snapshot[0] != self._epoch:
                self._snapshot = (self._epoch, self._serialize())
            return self._snapshot[1]
        return self._origin

    @_source.setter
    def _source(self, value) -> None:
        self._origin, self._snapshot = value, None

    def _current_source(self):
        return self._source

    def _changed(self, structure: bool = False) -> None:
        """Invalidate work derived from the previous state of the document."""
        self._epoch += 1
        if structure:
            self._layout_epoch += 1
        self._snapshot = None
        self._loader.reset()

    def _serialize(self, *, subset_fonts: bool = False) -> bytes:
        with io.BytesIO() as buffer:
            flags = pdfium_raw.FPDF_NO_INCREMENTAL
            # PDFium examines top-level text for every new font, including those
            # imported with pages. An imported font may also paint a nested form.
            if subset_fonts and self._fonts.has_new_fonts and not self._imports:
                flags |= getattr(pdfium_raw, "FPDF_SUBSET_NEW_FONTS", 0)
            self._pdf.save(buffer, flags=flags)
            return buffer.getvalue()

    @property
    def settings(self) -> Settings:
        """Read-only configuration; open another Document to change it.

        Page analysis and annotation loading share these settings for the full
        document lifetime. Replacing them would mix cached and fresh results.
        """
        return self._settings

    def _ensure_open(self) -> None:
        if self._closed:
            raise ValueError("document_closed")

    def _load(self, index: int, text_only: bool = False):
        """Native page handle; a page PDFium cannot load raises ``page_load_failed``.

        On first load, annotation appearances (filled form fields, text comments,
        stamps) are merged into the page content of this in-memory copy, so their
        text is extracted in place, as a viewer shows it. The file is not changed.
        ``text_only`` pages (see ``_text_only_switch``) serve text extraction only.
        """
        self._ensure_open()
        try:
            return self._loader.load(index, text_only)
        except PdfiumError:
            raise ValueError("page_load_failed") from None

    @property
    @serialized
    def page_count(self) -> int:
        self._ensure_open()
        return len(self._pdf)

    def __len__(self) -> int:
        return self.page_count

    @property
    @serialized
    def metadata(self) -> dict[str, str]:
        """Document information with PyMuPDF-style keys (title, author, creationDate, ...)."""
        self._ensure_open()
        return {_METADATA_KEYS[key]: value for key, value in self._pdf.get_metadata_dict().items()}

    @serialized
    def get_toc(self) -> list[list]:
        """Bookmarks as ``[level, title, page]``; level and page are 1-based, page -1 if unknown."""
        self._ensure_open()
        toc = []
        for bookmark in self._pdf.get_toc():
            destination = bookmark.get_dest()
            index = destination.get_index() if destination is not None else None
            toc.append([bookmark.level + 1, bookmark.get_title(),
                        index + 1 if index is not None else -1])
        return toc

    def load_page(self, index: int) -> Page:
        self._ensure_open()
        if isinstance(index, bool) or not isinstance(index, int):
            raise TypeError("page_index_must_be_integer")
        if index < 0:
            index += len(self)
        if not 0 <= index < len(self):
            raise IndexError("page_index_out_of_range")
        return Page(self, index)

    def __getitem__(self, index: int) -> Page:
        return self.load_page(index)

    def __iter__(self) -> Iterator[Page]:
        for index in range(len(self)):
            yield self.load_page(index)

    def _index(self, index: int, *, end: bool = False) -> int:
        if isinstance(index, bool) or not isinstance(index, int):
            raise TypeError("page_index_must_be_integer")
        count = len(self) + (1 if end else 0)
        if index < 0:
            index += count
        if not 0 <= index < count:
            raise IndexError("page_index_out_of_range")
        return index

    def _edit_document(self, indexes, function):
        self._ensure_open()
        if not indexes:
            return {}
        # Stage on an editable copy so a failed verification can also roll back
        # newly generated streams and resources, including across several pages.
        candidate = open_pdf(self._serialize(), self.settings, self._password)
        updated, occurrences = {}, 0
        try:
            fonts = self._fonts.for_copy(self._pdf, candidate)
            for index in indexes:
                replacements, deleted = function(candidate, index)
                if replacements:
                    occurrences += len(replacements)
                    if occurrences > _text_edit.MAX_MATCHES:
                        raise ValueError("too_many_matches")
                    updated[index] = (replacements, deleted)
            if updated:
                original = self._pdf
                original_fonts = self._fonts
                loader = PageLoader(candidate, self._current_source, self._password, self.settings)
                self._loader.reset()
                self._pdf, self._loader, self._fonts = candidate, loader, fonts
                candidate = None
                self._changed()
                original.close()
                original_fonts.clear()
        finally:
            if candidate is not None:
                candidate.close()
        return updated

    @serialized
    def replace_text(self, old: str, new: str, *, pages: int | Iterable[int] | None = None,
                     **options) -> dict[int, list[Replacement]]:
        """Replace text on all pages or on the given zero-based page indexes."""
        self._ensure_open()
        options = _text_edit.replace_options(old, new, **options)
        if pages is None:
            indexes = range(len(self))
        elif isinstance(pages, int):
            indexes = (self._index(pages),)
        else:
            indexes = tuple(dict.fromkeys(self._index(index) for index in pages))
        if options.count == 0:
            return {}
        updated = self._edit_document(
            indexes, lambda pdf, index: _text_edit.edit_page(pdf, index, options=options))
        return {index: result[0] for index, result in updated.items()}

    @serialized
    def new_page(self, pno: int = -1, *, width: float = 595, height: float = 842) -> Page:
        """Insert an empty page before ``pno`` (-1: at the end); A4 by default."""
        self._ensure_open()
        index = self._index(pno, end=True)
        size = [_edit._number(width, "width"), _edit._number(height, "height")]
        if not all(1 <= v <= 14400 for v in size):
            raise ValueError("invalid_page_size")
        if len(self) + 1 > self.settings.max_pages:
            raise ValueError("page_limit_exceeded")
        self._pdf.new_page(*size, index=index).close()
        self._changed(structure=True)
        return self.load_page(index)

    @serialized
    def insert_pdf(self, source, *, from_page: int = 0, to_page: int = -1, start_at: int = -1,
                   password: str = "") -> None:
        """Copy pages ``from_page``..``to_page`` (inclusive, zero-based) of another PDF in.

        ``source`` is a Document, path, bytes or binary stream. The pages go before
        ``start_at`` (-1: at the end). ``from_page > to_page`` copies in reverse order.
        """
        self._ensure_open()
        start = self._index(start_at, end=True)
        # Imported pages can keep referring to objects of their source document, so
        # each source stays open until this document closes. A private in-memory
        # copy is used: a caller's Document may close, a file must not stay locked.
        if isinstance(source, Document):
            source._ensure_open()
            data, password = source._serialize(), source._password
        else:
            data = read_source(source, self.settings)
            if isinstance(data, Path):
                data = data.read_bytes()
        other = open_pdf(data, self.settings, password)
        try:
            count = len(other)
            bounds = [v + count if isinstance(v, int) and not isinstance(v, bool) and v < 0 else v
                      for v in (from_page, to_page)]
            if any(isinstance(v, bool) or not isinstance(v, int) or not 0 <= v < count
                   for v in bounds):
                raise IndexError("page_index_out_of_range")
            first, last = bounds
            pages = (list(range(first, last + 1)) if first <= last
                     else list(range(first, last - 1, -1)))
            if len(self) + len(pages) > self.settings.max_pages:
                raise ValueError("page_limit_exceeded")
            try:
                self._pdf.import_pages(other, pages=pages, index=start)
            except PdfiumError:
                raise ValueError("pdf_import_failed") from None
        except BaseException:
            other.close()
            raise
        self._imports.append(other)
        self._changed(structure=True)

    @serialized
    def delete_page(self, pno: int = -1) -> None:
        self.delete_pages([pno])

    @serialized
    def delete_pages(self, pages: Iterable[int]) -> None:
        """Remove the pages with these zero-based indices; at least one page must remain."""
        self._ensure_open()
        indices = sorted({self._index(p) for p in pages}, reverse=True)
        if not indices:
            return
        if len(indices) >= len(self):
            raise ValueError("cannot_delete_every_page")
        try:
            for index in indices:
                pdfium_raw.FPDFPage_Delete(self._pdf.raw, index)
        finally:
            self._changed(structure=True)

    @serialized
    def move_page(self, pno: int, to: int = -1) -> None:
        """Move page ``pno`` before page ``to`` (-1: to the end), as PyMuPDF does."""
        self._ensure_open()
        source, count = self._index(pno), len(self)
        target = count - 1 if to == -1 else self._index(to)
        if to != -1 and target > source:
            target -= 1
        if target == source:
            return
        pages = (ctypes.c_int * 1)(source)
        try:
            if not pdfium_raw.FPDF_MovePages(self._pdf.raw, pages, 1, target):
                raise ValueError("page_move_failed")
        finally:
            self._changed(structure=True)

    @serialized
    def tobytes(self) -> bytes:
        """The document in its current state, edits included, as a new PDF file's bytes."""
        self._ensure_open()
        return self._serialize(subset_fonts=True)

    @serialized
    def save(self, filename: str | Path, *, overwrite: bool = False) -> None:
        """Write the current state to ``filename``.

        An existing file is replaced only with ``overwrite=True`` (atomically), and
        never the file this document was opened from: save elsewhere, or open bytes.
        """
        self._ensure_open()
        target = Path(filename)
        if isinstance(self._origin, Path) and target.resolve() == self._origin:
            raise ValueError("cannot_overwrite_open_source")
        data = self._serialize(subset_fonts=True)
        if not overwrite:
            with target.open("xb") as stream:
                stream.write(data)
            return
        handle, temporary = tempfile.mkstemp(prefix=".sailing-", suffix=".pdf",
                                             dir=target.resolve().parent)
        try:
            with os.fdopen(handle, "wb") as stream:
                stream.write(data)
            os.replace(temporary, target)
        except BaseException:
            Path(temporary).unlink(missing_ok=True)
            raise

    def extract(self, output_dir: str | Path | None = None, *, dpi: int = 96,
                render_pages: bool = True, extract_images: bool = True,
                workers: int = 1, tables: bool = True,
                document_files: bool = True) -> DocumentResult:
        """``sailing_pdf.extract`` on this open document."""
        return extract_document(self, output_dir, dpi=dpi, render_pages=render_pages,
                                extract_images=extract_images, workers=workers, tables=tables,
                                document_files=document_files)

    @serialized
    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self._loader.close()
        finally:
            try:
                self._pdf.close()
            finally:
                self._fonts.clear()
                self._source, self._password = None, ""
                imports, self._imports = self._imports, []
                for other in imports:  # after the document that refers to them
                    other.close()

    def __enter__(self) -> Document:
        self._ensure_open()
        return self

    def __exit__(self, *_args) -> None:
        self.close()


def open(source: PdfSource | None = None, *, stream: bytes | None = None,
         filetype: str | None = None, password: str = "",
         settings: Settings | None = None) -> Document:
    """Open a PDF from a path, bytes or a binary stream.

    ``stream=`` and ``filetype="pdf"`` are accepted for PyMuPDF-style calls.
    """
    if (source is None) == (stream is None):
        raise TypeError("pass_exactly_one_of_source_or_stream")
    if filetype is not None and filetype.lower().lstrip(".") != "pdf":
        raise ValueError("unsupported_filetype")
    return Document(source if stream is None else stream, password=password, settings=settings)
