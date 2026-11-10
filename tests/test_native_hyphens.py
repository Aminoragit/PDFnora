# SPDX-License-Identifier: Apache-2.0
"""Visible native line-end hyphens on an unchanged published paper."""

from __future__ import annotations

from collections import Counter
import hashlib
import json
from pathlib import Path

from pypdf import PdfReader
import pytest

import sailing_pdf
from sailing_pdf import _native_hyphens, _ocr, _process, paper_columnfix as core

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def original():
    before = json.loads((ROOT / "docs/web-real-dinov2-text-after.json").read_text(encoding="utf-8"))
    path = ROOT / ".venv/web-real-corpus/dinov2-v2.pdf"
    if not path.is_file():
        pytest.skip("Published original is not cached")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before["input_sha256"]
    return path, before


def test_original_hidden_line_end_hyphens_keep_visible_text_and_physical_words(
    original, monkeypatch
):
    path, before = original
    independent = PdfReader(path).pages[3].extract_text()
    assert "Wein-\nzaepfel" in independent and "Ma-\nhajan" in independent
    monkeypatch.setattr(
        _process, "run_bounded", lambda *_a, **_k: pytest.fail("hyphen started OCR")
    )
    monkeypatch.setattr(_ocr, "run_bounded", _process.run_bounded)
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document[3]
        result = page.extract()
        assert result.text == before["text"].replace("Wein zaepfel", "Wein-zaepfel").replace(
            "Ma hajan", "Ma-hajan"
        )
        assert "self-supervised" in result.text and "fine-grained" in result.text
        assert "Hénaff" in result.text
        words = page.get_text("words")
        assert len(words) == len(before["words"])
        for actual, old in zip(words, before["words"]):
            if old[4].endswith(("Wein", "Ma")):
                assert actual[4] == old[4] + "-"
                assert actual[:2] == tuple(old[:2]) and actual[3] == old[3]
                assert actual[2] > old[2] and actual[5:] == tuple(old[5:])
            else:
                assert actual == tuple(old)
        glyphs, chars = page._memo["prepared"]
        assert len(glyphs) == before["glyphs"] + 2
        restored = [g for g in glyphs if g.index in (2027, 2366)]
        assert len(restored) == 2 and all(g.char == "-" for g in restored)
        assert chars[2027] == chars[2366] == "-"
        lines = page._memo["word_source_lines"]
        assert Counter(
            g.index for line in lines for group in line._groups for g in group
        ) == Counter(g.index for g in glyphs)
        assert not result.diagnostics.warnings and not page.find_tables()


@pytest.mark.parametrize("defect", ["not_hyphen", "invalid_box", "budget"])
def test_original_hyphen_metadata_rejection_keeps_input_atomic(original, monkeypatch, defect):
    path, _ = original
    baseline = json.loads(
        (ROOT / "docs/web-real-dinov2-text-before.json").read_text(encoding="utf-8")
    )
    glyphs = [core.Glyph(*row) for row in baseline["geometry"]]
    chars = baseline["raw_chars"]
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document._load(3)
        textpage = page.get_textpage()
        try:
            queries = []
            check = _native_hyphens.raw.FPDFText_IsHyphen

            def flag(*args):
                queries.append(args[1])
                return 0 if defect == "not_hyphen" else check(*args)

            monkeypatch.setattr(_native_hyphens.raw, "FPDFText_IsHyphen", flag)
            if defect == "budget":
                monkeypatch.setattr(_native_hyphens, "MAX_HYPHENS", 1)
            if defect == "invalid_box":
                monkeypatch.setattr(
                    _native_hyphens.raw, "FPDFText_GetLooseCharBox", lambda *_: False
                )
            actual, raw = _native_hyphens.restore(
                textpage.raw, glyphs, chars, core.visible_matrix(page), 0, 244.8, 158.4
            )
            assert actual is glyphs and raw is chars
            assert len(queries) == (0 if defect == "budget" else 2)
            if defect == "budget":
                ordinary = ["" if ch in ("\ufffe", "\x02") else ch for ch in chars]
                actual, unchanged = _native_hyphens.restore(
                    textpage.raw, glyphs, ordinary, core.visible_matrix(page), 0, 244.8, 158.4
                )
                assert actual is glyphs and unchanged is ordinary and not queries
        finally:
            textpage.close()
            page.close()


def test_hyphen_metadata_failure_does_not_return_a_partially_changed_page(original, monkeypatch):
    path, _ = original
    baseline = json.loads(
        (ROOT / "docs/web-real-dinov2-text-before.json").read_text(encoding="utf-8")
    )
    glyphs = [core.Glyph(*row) for row in baseline["geometry"]]
    chars = baseline["raw_chars"]
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document._load(3)
        textpage = page.get_textpage()
        try:
            check = _native_hyphens.raw.FPDFText_IsHyphen

            def failed(textpage, index):
                if index == 2366:
                    raise core.pdfium.PdfiumError("injected marker metadata failure")
                return check(textpage, index)

            monkeypatch.setattr(_native_hyphens.raw, "FPDFText_IsHyphen", failed)
            actual, raw = _native_hyphens.restore(
                textpage.raw, glyphs, chars, core.visible_matrix(page), 0, 244.8, 158.4
            )
            assert actual is glyphs and raw is chars
        finally:
            textpage.close()
            page.close()
