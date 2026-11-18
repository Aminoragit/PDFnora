# SPDX-License-Identifier: Apache-2.0
"""sailing_pdf: fast local PDF text, table and image extraction on PDFium, with reading order,
plus page editing, merging and annotations."""
from ._edit import Annotation
from ._text_edit import Replacement
from .document import Document, Page, Pixmap, TableList, open
from .extraction import (
    Block, Diagnostics, DocumentResult, PageResult, PixelBox, Table, TableCell, extract,
)
from .paper_columnfix import (
    LAYOUT_VERSION, Box, LayoutResult, Paragraph, Settings, TextLine, Word, analyze_page,
    analyze_pdf,
)
from ._isolated import extract_isolated
from ._fast_text import extract_text

__version__ = "0.6.0"


def engine_info() -> dict:
    """What this installation runs on, for deployment checks and support requests.

    ``bundled_engine`` is False when an installed pypdfium2 serves as the engine,
    ``native_core`` is False when the C layout core is missing (same results, slower),
    ``text_only_parsing`` tells whether the engine has sailing's text-only parser,
    and ``text_editing`` tells whether it can replace existing text.
    """
    from . import _engine, paper_columnfix

    return {"version": __version__, "engine": _engine.ENGINE_VERSION,
            "bundled_engine": _engine.BUNDLED, "native_core": paper_columnfix._native is not None,
            "text_only_parsing": paper_columnfix._text_only_switch() is not None,
            "text_editing": _engine.TEXT_EDITING}


__all__ = [
    "__version__", "engine_info", "LAYOUT_VERSION", "Annotation", "Replacement", "Document", "Page", "Pixmap",
    "open", "extract",
    "extract_isolated", "extract_text",
    "Box", "PixelBox", "Block", "Table", "TableCell", "TableList", "Diagnostics", "Settings",
    "LayoutResult", "Paragraph", "TextLine", "Word", "PageResult", "DocumentResult", "analyze_page",
    "analyze_pdf",
]
