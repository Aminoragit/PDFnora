# SPDX-License-Identifier: Apache-2.0
"""Identify full XFA without decoding XML, running scripts or loading forms."""
from __future__ import annotations

from dataclasses import replace

from ._engine import pdfium_raw as raw

WARNING = 'xfa_dynamic_content_not_extracted'


def full_xfa(pdf):
    if pdf is None or not hasattr(pdf, 'raw'):
        return False
    known = getattr(pdf, '_pdfnora_full_xfa', None)
    if known is None:
        query = getattr(raw, 'FPDF_GetFormType', None)
        known = bool(query is not None and query(pdf.raw) == raw.FORMTYPE_XFA_FULL)
        pdf._pdfnora_full_xfa = known
    return known


def page_full_xfa(page):
    return full_xfa(getattr(page, 'pdf', getattr(page, '_document', None)))


def layout_result(page, result):
    if not page_full_xfa(page):
        return result
    return replace(result, kind='unsupported_xfa', confidence=0.0,
                   warnings=tuple(dict.fromkeys((*result.warnings, WARNING))))
