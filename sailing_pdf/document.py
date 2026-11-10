# SPDX-License-Identifier: Apache-2.0
"""Small document/page facade. Native handles stay private and are closed eagerly."""
from __future__ import annotations

import io
from dataclasses import replace
from pathlib import Path
from typing import Iterable, Iterator

from ._engine import PdfiumError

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
    """

    def __init__(self, document: Document, number: int):
        self._document = document
        self._number = number
        self._memo: dict = {}  # see extraction.extract_page; a document never changes

    @property
    def number(self) -> int:
        """Read-only zero-based index; load another Page to select a new index."""
        return self._number

    def _size_and_rotation(self) -> tuple[Box, int]:
        self._document._ensure_open()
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
        self._document._ensure_open()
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
        word_no)``. Coordinates are visible-page top-left points.
        """
        if option == "words":
            return self._words()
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
    def _words(self) -> list[tuple]:
        # Every visible glyph, table cells included, in the page's reading order.
        self._document._ensure_open()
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
        self._document._ensure_open()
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
        page = self._document._load(self.number)
        try:
            return Pixmap(render_page(page, dpi, self._document.settings))
        finally:
            page.close()


class Document:
    """Local, read-only PDF. Use a context manager to release resources promptly.

    ``source`` is a local path, PDF bytes or a readable binary stream. Calls into
    PDFium are serialized process-wide, so sharing this package across threads is
    safe but not parallel; use processes for throughput.
    """

    @serialized
    def __init__(self, source: PdfSource, *, password: str = "", settings: Settings | None = None):
        self._closed = True
        self._settings = settings or Settings()
        source = read_source(source, self.settings)
        if isinstance(source, Path):
            source = source.resolve()
        self.name = str(source) if isinstance(source, Path) else ""
        self._pdf = open_pdf(source, self.settings, password)
        # Kept for worker processes, which open their own copy (extract(workers=...)).
        self._source, self._password = source, password
        self._loader = PageLoader(self._pdf, source, password, self.settings)
        self._closed = False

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
                self._source, self._password = None, ""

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
