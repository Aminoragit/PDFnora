# SPDX-License-Identifier: Apache-2.0
"""Plain page text in the PDF's own order: no reading-order analysis, tables or OCR.

The fastest text path, on the same terms as PyMuPDF's ``page.get_text()`` (which does
not sort either): pages are parsed text-only, and each page's visible text is read in
one engine call. Columns may interleave and tables read cell by cell in content order;
``analyze_pdf`` and ``extract`` do the layout work.
"""
from __future__ import annotations

import codecs
import ctypes
from pathlib import Path

from ._engine import PdfiumError, pdfium_raw as raw
from ._lock import serialized

_LINE_WRAP = str.maketrans({chr(0xFFFE): "-", "\x02": "-"})  # PDFium's mark for a drawn line-end hyphen


def page_text(page, settings) -> str:
    """Visible text of a loaded page (text-only pages are enough)."""
    from .paper_columnfix import page_box

    textpage = raw.FPDFText_LoadPage(page.raw)
    if not textpage:
        raise ValueError("page_load_failed")
    try:
        count = raw.FPDFText_CountChars(textpage)
        if count > settings.max_chars_per_page:
            raise ValueError("char_limit_exceeded")
        if count <= 0:
            return ""
        left, bottom, right, top = page_box(page)
        # The visible text is usually at most every character: one pass with room for
        # its terminator and one more value suffices. A full buffer may be truncated,
        # so that text is measured and read again.
        size = count + 2
        buffer = (ctypes.c_ushort * size)()
        written = raw.FPDFText_GetBoundedText(textpage, left, top, right, bottom, buffer, size)
        if written >= size:
            size = raw.FPDFText_GetBoundedText(textpage, left, top, right, bottom, None, 0) + 1
            buffer = (ctypes.c_ushort * size)()
            written = raw.FPDFText_GetBoundedText(textpage, left, top, right, bottom, buffer, size)
        data = ctypes.string_at(ctypes.addressof(buffer), max(0, min(written, size)) * 2)
        text = codecs.decode(data, "utf-16-le", errors="ignore")
    finally:
        raw.FPDFText_ClosePage(textpage)
    return text.replace("\r\n", "\n").replace("\r", "\n").translate(_LINE_WRAP).rstrip("\x00")


@serialized
def extract_text(source, *, password: str = "", settings=None) -> list[str]:
    """Each page's text in content order, as a list (one string per page).

    Same terms as PyMuPDF ``page.get_text()``: no column, table or OCR handling, form
    field values only as drawn in the page itself. ``source`` is a path, bytes or a
    binary stream. Limits of ``settings`` (pages, characters, output) apply.
    """
    from .paper_columnfix import Settings, _load_page, _map_file, open_pdf, read_source

    settings = settings or Settings()
    source = read_source(source, settings)
    if isinstance(source, Path):
        source = _map_file(source)  # read in place, without a system call per block
    pdf = open_pdf(source, settings, password)
    try:
        texts, total = [], 0
        for index in range(len(pdf)):
            try:
                page = _load_page(pdf, index, True)
            except PdfiumError:
                raise ValueError("page_load_failed") from None
            try:
                text = page_text(page, settings)
            finally:
                page.close()
            total += len(text)
            if total > settings.max_output_chars:
                raise ValueError("output_limit_exceeded")
            texts.append(text)
        return texts
    finally:
        pdf.close()
