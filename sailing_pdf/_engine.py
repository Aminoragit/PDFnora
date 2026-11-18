# SPDX-License-Identifier: Apache-2.0
"""The PDF engine sailing_pdf runs on.

sailing_pdf ships its own engine: a PDFium build with sailing's text-extraction changes
(see pdfium/README.md) and its Python bindings in ``sailing_pdf._pdfium``. Where a
package carries no engine binary for the platform, an installed pypdfium2 serves
instead. ``SAILING_PDF_ENGINE=bundled`` or ``=pypdfium2`` chooses explicitly.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

if sys.platform.startswith(("win32", "cygwin", "msys")):
    BINARY_NAME = "sailing_pdfium.dll"
elif sys.platform.startswith(("darwin", "ios")):
    BINARY_NAME = "libsailing_pdfium.dylib"
else:
    BINARY_NAME = "libsailing_pdfium.so"

_choice = os.environ.get("SAILING_PDF_ENGINE", "").strip().lower()
if _choice not in ("", "bundled", "pypdfium2"):
    raise ImportError("SAILING_PDF_ENGINE must be 'bundled' or 'pypdfium2'")
_bundled_binary = Path(__file__).with_name("_pdfium") / "_raw" / BINARY_NAME

if _choice == "bundled" or (_choice == "" and _bundled_binary.is_file()):
    from . import _pdfium as pdfium
    from ._pdfium import raw as pdfium_raw
    from ._pdfium._raw import bindings as _bindings
    from ._pdfium._raw.version import PDFIUM_INFO

    BUNDLED = True
    ENGINE_VERSION = f"sailing-pdfium {PDFIUM_INFO}"
else:
    try:
        import pypdfium2 as pdfium
        import pypdfium2.raw as pdfium_raw
        import pypdfium2_raw.bindings as _bindings
    except ImportError as error:
        raise ImportError("this sailing_pdf package has no engine for the platform; "
                          "install pypdfium2 or a sailing-pdf wheel that bundles one") from error
    from importlib.metadata import version

    BUNDLED = False
    ENGINE_VERSION = f"pypdfium2 {version('pypdfium2')}"

PdfiumError = pdfium.PdfiumError
LIBRARY = _bindings._libs["pdfium"]  # the loaded engine library (ctypes)
TEXT_EDITING = BUNDLED and all(
    getattr(LIBRARY, symbol, None) is not None
    for symbol in (
        "FPDF_SailingTextEditingVersion", "FPDFTextObj_GetSourceSpan",
        "FPDFTextObj_CountCodes", "FPDFTextObj_GetCodeInfo", "FPDFTextObj_GetCodeBytes",
        "FPDFPage_GetContentStream", "FPDFPage_SetContentStream", "FPDFFont_GetCharcode",
        "FPDFTextObj_CopyEditStyle",
    )
)

__all__ = ["BUNDLED", "ENGINE_VERSION", "LIBRARY", "TEXT_EDITING", "PdfiumError", "pdfium", "pdfium_raw"]
