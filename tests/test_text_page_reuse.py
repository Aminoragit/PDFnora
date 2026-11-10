# SPDX-License-Identifier: Apache-2.0
"""Scalar cluster metadata avoids reloading a real native text page."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

import sailing_pdf
from sailing_pdf import paper_columnfix as core
from sailing_pdf._native_text_clusters import PreparedCharacters, prepare, SharedGlyphs

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def original():
    path = ROOT / ".venv/web-real-corpus/dinov2-v2.pdf"
    if not path.is_file():
        pytest.skip("Published original is not cached")
    assert (
        hashlib.sha256(path.read_bytes()).hexdigest()
        == "3add205547f3ece5fb1ac7a91720aa9fabf02d9cde29a096643ff022449f3e91"
    )
    before = json.loads(
        (ROOT / "docs/web-real-text-page-reuse-before.json").read_text(encoding="utf-8")
    )
    return path, before


def test_actual_original_opens_text_page_once_and_preserves_all_output(original, monkeypatch):
    path, before = original
    raw = core.pdfium_raw
    loads, closed = [], []
    load, close = raw.FPDFText_LoadPage, raw.FPDFText_ClosePage

    def counted_load(*args):
        loads.append(1)
        return load(*args)

    def counted_close(*args):
        closed.append(1)
        return close(*args)

    monkeypatch.setattr(raw, "FPDFText_LoadPage", counted_load)
    monkeypatch.setattr(raw, "FPDFText_ClosePage", counted_close)
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document[3]
        assert page.extract().text == before["text"]
        assert page.get_text("words") == [tuple(w) for w in before["words"]]
        assert len(loads) == len(closed) == 1
        prepared = page._memo["prepared"]
        assert isinstance(prepared, PreparedCharacters)
        assert len(prepared) == 2 and len(prepared.cluster_metadata) == 16
        assert all(
            info is None
            or (type(info[0]) is int and type(info[1]) is float and type(info[2]) is float)
            for info in prepared.cluster_metadata.values()
        )


def test_borrowed_text_page_stays_open_until_original_owner_closes_it(original):
    path, _ = original
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document._load(3)
        try:
            prepared = core._characters(page, document.settings)
            textpage = page.get_textpage()
            try:
                glyphs, chars = prepared
                again = prepare(textpage, glyphs, chars)
                assert textpage.count_chars() > 0
                assert again.cluster_metadata == prepared.cluster_metadata
                with SharedGlyphs(page, chars, metadata=again.cluster_metadata) as clusters:
                    first, second = (next(g for g in glyphs if g.index == i) for i in (524, 525))
                    assert clusters(first, second) == 2
                    assert clusters.textpage is None
            finally:
                textpage.close()
        finally:
            page.close()


def test_prefill_metadata_failure_preserves_real_text_with_lazy_fallback(original, monkeypatch):
    from sailing_pdf import _native_text_clusters as clusters

    path, before = original
    get_origin = clusters.raw.FPDFText_GetCharOrigin

    def failed_origin(textpage, index, x, y):
        if index == 259:
            raise core.pdfium.PdfiumError("injected prefill metadata failure")
        return get_origin(textpage, index, x, y)

    monkeypatch.setattr(clusters.raw, "FPDFText_GetCharOrigin", failed_origin)
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document[3]
        result = page.extract()
        assert result.text == before["text"]
        assert page.get_text("words") == [tuple(w) for w in before["words"]]
        assert "overlapping_text" in result.diagnostics.warnings
