# SPDX-License-Identifier: Apache-2.0
"""Real native ligatures survive overprint removal without OCR."""

from __future__ import annotations

from collections import Counter
import hashlib
import json
from pathlib import Path
import unicodedata

from pypdf import PdfReader
import pytest

import sailing_pdf
from sailing_pdf._reading_order import clean_glyphs
from sailing_pdf.paper_columnfix import Glyph

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def original():
    before = json.loads(
        (ROOT / "docs/web-real-dinov2-text-before.json").read_text(encoding="utf-8")
    )
    path = ROOT / ".venv/web-real-corpus/dinov2-v2.pdf"
    if not path.is_file():
        pytest.skip("Published original is not cached")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before["input_sha256"]
    return path, before, [Glyph(*row) for row in before["geometry"]]


def test_original_ligature_name_and_words_match_independent_text_without_ocr(original, monkeypatch):
    from sailing_pdf import _ocr, _process

    path, before, _ = original
    independent = unicodedata.normalize("NFKC", PdfReader(path).pages[3].extract_text())
    assert "Hénaff" in independent
    monkeypatch.setattr(
        _process, "run_bounded", lambda *_a, **_k: pytest.fail("native ligature started OCR")
    )
    monkeypatch.setattr(_ocr, "run_bounded", _process.run_bounded)
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document[3]
        result = page.extract()
        expected_text = before["text"].replace("Hénaf et al.", "Hénaff et al.")
        expected_text = expected_text.replace("Wein zaepfel", "Wein-zaepfel").replace(
            "Ma hajan", "Ma-hajan"
        )
        assert result.text == expected_text
        assert "Hénaff et al., 2019" in result.text
        assert "duplicate_text_removed" not in result.diagnostics.warnings
        assert "overlapping_text" not in result.diagnostics.warnings
        expected = [
            tuple([*w[:4], w[4].replace("Hénaf", "Hénaff"), *w[5:]]) for w in before["words"]
        ]
        # The later hyphen recovery restores two physically drawn line-end
        # marks omitted by this phase's historical baseline.
        for index, word in enumerate(expected):
            if word[4].endswith(("Wein", "Ma")):
                right = 539.66064453125 if word[4].endswith("Wein") else 539.5347290039062
                expected[index] = (*word[:2], right, word[3], word[4] + "-", *word[5:])
        assert page.get_text("words") == expected
        assert not page.find_tables()  # The diagram remains outside table inference.


def test_different_native_objects_still_remove_an_actual_geometry_overprint(original):
    path, before, glyphs = original
    first = next(g for g in glyphs if g.index == 524)
    other = next(g for g in glyphs if g.index == 1076)
    moved = Glyph(other.index, other.char, first.x0, first.y0, first.x1, first.y1, first.upright)
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document._load(3)
        try:
            kept, duplicates, overlap = clean_glyphs(
                [first, moved], page=page, chars=before["raw_chars"]
            )
            assert kept == [first] and duplicates == 1 and not overlap
        finally:
            page.close()


def test_unrecognized_shared_origin_keeps_characters_and_warns(original):
    path, before, glyphs = original
    samples = [g for g in glyphs if g.index in (524, 525)]
    altered = [Glyph(g.index, "A", g.x0, g.y0, g.x1, g.y1, g.upright) for g in samples]
    chars = list(before["raw_chars"])
    chars[524] = chars[525] = "A"
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document._load(3)
        try:
            kept, duplicates, overlap = clean_glyphs(altered, page=page, chars=chars)
            assert Counter(g.index for g in kept) == Counter((524, 525))
            assert duplicates == 0 and overlap
        finally:
            page.close()


def test_native_cluster_metadata_budget_preserves_text_and_fast_path(original, monkeypatch):
    from sailing_pdf import _native_text_clusters as clusters

    path, before, glyphs = original
    samples = [g for g in glyphs if g.index in (524, 525)]
    ordinary = [g for g in glyphs if g.index in (523, 524)]
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document._load(3)
        try:
            queries = []
            get_object = clusters.raw.FPDFText_GetTextObject

            def counted(*args):
                queries.append(args[1])
                return get_object(*args)

            monkeypatch.setattr(clusters.raw, "FPDFText_GetTextObject", counted)
            monkeypatch.setattr(clusters, "MAX_CLUSTER_CHARACTERS", 1)
            kept, duplicates, overlap = clean_glyphs(ordinary, page=page, chars=before["raw_chars"])
            assert kept == ordinary and not duplicates and not overlap and not queries
            kept, duplicates, overlap = clean_glyphs(samples, page=page, chars=before["raw_chars"])
            assert kept == samples and duplicates == 0 and overlap
            assert len(queries) == 1
        finally:
            page.close()


def test_unavailable_native_cluster_metadata_does_not_delete_a_letter(original, monkeypatch):
    path, before, glyphs = original
    samples = [g for g in glyphs if g.index in (524, 525)]
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document._load(3)
        try:

            def failed_textpage():
                raise sailing_pdf.paper_columnfix.pdfium.PdfiumError("injected text page failure")

            monkeypatch.setattr(page, "get_textpage", failed_textpage)
            kept, duplicates, overlap = clean_glyphs(samples, page=page, chars=before["raw_chars"])
            assert kept == samples and duplicates == 0 and overlap
        finally:
            page.close()


def test_three_character_ligature_uses_shared_native_ownership_for_every_piece(
    original, monkeypatch
):
    from sailing_pdf import _native_text_clusters as clusters

    path, before, glyphs = original
    first = next(g for g in glyphs if g.index == 259)
    pieces = [
        Glyph(i, text, first.x0, first.y0, first.x1, first.y1, first.upright)
        for i, text in zip((259, 260, 261), "ffi")
    ]
    chars = list(before["raw_chars"])
    chars[259:262] = list("ffi")
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document._load(3)
        try:
            # Reuse real text-object ownership; move only the third character's
            # reported origin to model a three-piece expansion. No PDF is made.
            origin = clusters.raw.FPDFText_GetCharOrigin

            def shared_origin(textpage, index, x, y):
                return origin(textpage, 259 if index == 261 else index, x, y)

            monkeypatch.setattr(clusters.raw, "FPDFText_GetCharOrigin", shared_origin)
            kept, duplicates, overlap = clean_glyphs(pieces, page=page, chars=chars)
            assert "".join(g.char for g in kept) == unicodedata.normalize("NFKD", "\ufb03")
            assert not duplicates and not overlap
        finally:
            page.close()
