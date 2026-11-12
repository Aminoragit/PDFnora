# SPDX-License-Identifier: Apache-2.0
"""An original TeX negation slash and equals sign form a single not-equal."""

import hashlib
import json
from pathlib import Path
import ctypes
from dataclasses import replace
from collections import Counter

import pytest
import sailing_pdf
from sailing_pdf import _ocr, _process, paper_columnfix as core
from sailing_pdf import _native_math_structure as structure
from sailing_pdf import (
    _native_math_encoding as mapping,
    _native_math_overlays as overlays,
)
from cache_files import cached

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def original():
    source = json.loads((ROOT / "docs/web-real-two-column-primes.json").read_text())
    raw = json.loads((ROOT / "docs/web-real-two-column-after.json").read_text())
    path = cached("web-real-corpus/dino-iccv2021.pdf")
    assert (
        hashlib.sha256(path.read_bytes()).hexdigest()
        == source["input_sha256"]
        == raw["input_sha256"]
    )
    return path, source, raw


@pytest.fixture(scope="module")
def borrowed(original):
    path, _source, raw = original
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document._load(2)
        try:
            textpage = page.get_textpage()
            try:
                yield textpage, raw
            finally:
                textpage.close()
        finally:
            page.close()


def prepared(source):
    return [core.Glyph(*row) for row in source["glyphs"]], list(source["raw_chars"])


def test_original_not_equal_changes_presentation_without_losing_source_glyphs(
    monkeypatch,
    original,
):
    path, source, _raw = original
    monkeypatch.setattr(structure, "repair", lambda _page, layout, **_kwargs: layout)

    def forbidden(*_args, **_kwargs):
        raise AssertionError("native not-equal restoration started OCR")

    monkeypatch.setattr(_ocr, "run_bounded", forbidden)
    monkeypatch.setattr(_process, "run_bounded", forbidden)
    with sailing_pdf.open(
        path, settings=sailing_pdf.Settings(ocr="auto", ocr_languages="eng")
    ) as document:
        page = document[2]
        result = page.extract()
        assert "x′≠ x" in result.text
        assert result.text.count("≠") == 1
        assert result.text.count("′") == 3 and result.text.count("∑") == 3
        assert "native_math_overlay_restored" in result.diagnostics.warnings
        assert "native_math_overlay_unapplied" not in result.diagnostics.warnings
        glyphs, chars = page._memo["prepared"]
        assert [
            (g.index, g.char, g.x0, g.y0, g.x1, g.y1, g.upright) for g in glyphs
        ] == [tuple(row) for row in source["glyphs"]]
        assert chars == source["raw_chars"]
        assert page._memo["native_font_mapping_work"]["overlays"] == (
            (4521, 4522, "≠"),
        )
        words = page.get_text("words")
        expected = [
            (*word[:4], "x′≠" if word[4] == "x′6=" else word[4], *word[5:])
            for word in source["words"]
        ]
        # The row-order fix reads the subscript row of Eq. (1) left to right: θs (under
        # g, x 178) before s (after τ, x 218); the snapshot has them the other way round
        # (centres 0.27 pt apart; docs/row-order-fix-2026-11-11.md). Block, line and
        # word numbers follow the output position.
        k = next(k for k, word in enumerate(expected) if (round(word[0], 2), word[4]) == (218.4, "s"))
        assert (round(expected[k + 1][0], 2), expected[k + 1][4]) == (177.95, "θs")
        expected[k], expected[k + 1] = ((*expected[k + 1][:5], *expected[k][5:]),
                                        (*expected[k][:5], *expected[k + 1][5:]))
        assert words == expected
        old_code = next(
            block["text"]
            for block in source["blocks"]
            if block["markdown"].startswith("```\n")
        )
        assert (
            next(b.content for b in result.blocks if b.markdown.startswith("```\n"))
            == old_code
        )


@pytest.mark.parametrize("case", ["shifted_base", "wrong_base_unicode"])
def test_original_overlay_requires_matching_base_geometry_and_unicode(
    monkeypatch, borrowed, case
):
    textpage, source = borrowed
    glyphs, chars = prepared(source)
    if case == "shifted_base":
        glyphs = [
            core.Glyph(g.index, g.char, g.x0 + 12, g.y0, g.x1 + 12, g.y1, g.upright)
            if g.index == 4522
            else g
            for g in glyphs
        ]
    else:
        native = mapping.raw.FPDFText_GetUnicode
        monkeypatch.setattr(
            mapping.raw,
            "FPDFText_GetUnicode",
            lambda handle, index: ord("<") if index == 4522 else native(handle, index),
        )
    result = mapping.restore(textpage, (glyphs, chars))
    info = result.font_mapping_info
    assert info["overlays"] == ()
    assert info["shape_renders"] == 6  # Reject the pair before an extra raster.
    assert info["changed"] == (2691, 4476, 4504, 4510, 4518, 4542)
    assert "native_math_mapping_uncertain" in info["warnings"]
    assert textpage.count_chars() > 0


def test_original_digit_six_ink_does_not_confirm_a_negation_slash(
    monkeypatch, borrowed
):
    import math
    from contextlib import closing
    from PIL import Image
    from sailing_pdf import _native_mapping

    textpage, source = borrowed
    digit = next(g for g in source["glyphs"] if g[0] == 5196)
    obj = mapping.raw.FPDFText_GetTextObject(textpage.raw, 4521)
    key = ctypes.cast(obj, ctypes.c_void_p).value
    owned = []
    native_ink = _native_mapping._object_ink
    with closing(
        Image.open(ROOT / "docs/assets/dino-iccv2021-page3-original.png")
    ) as page_image:
        sx, sy = page_image.width / 612, page_image.height / 792
        box = (
            math.floor(digit[2] * sx),
            math.floor(digit[3] * sy),
            math.ceil(digit[4] * sx),
            math.ceil(digit[5] * sy),
        )
        with closing(page_image.convert("L")) as gray, closing(gray.crop(box)) as six:
            assert six.getextrema()[0] < 240  # The original footer digit is gray.

            def wrong_ink(page, obj, budget, scale=3):
                if ctypes.cast(obj, ctypes.c_void_p).value == key:
                    result = six.copy()
                    owned.append(result)
                    return result
                return native_ink(page, obj, budget, scale)

            monkeypatch.setattr(_native_mapping, "_object_ink", wrong_ink)
            result = mapping.restore(textpage, prepared(source))
    assert result.font_mapping_info["overlays"] == ()
    assert result.font_mapping_info["changed"] == (2691, 4476, 4504, 4510, 4518, 4542)
    assert "native_math_mapping_uncertain" in result.font_mapping_info["warnings"]
    assert len(owned) == 1
    with pytest.raises(ValueError):
        owned[0].getpixel((0, 0))


def frozen_equation(source):
    glyphs = {g[0]: core.Glyph(*g) for g in source["glyphs"]}
    record = next(
        line
        for block in source["blocks"]
        for line in block["lines"]
        if line["text"] == "x′6= x"
    )
    line = core.TextLine(
        record["text"],
        core.Box(**record["rect"]),
        tuple(tuple(glyphs[i] for i in group) for group in record["groups"]),
    )
    block = core.Paragraph(line.text, line.bbox, (line,))
    return core.LayoutResult(
        3, "two_column", 297, 0.85, line.text, (line,), (), (block,)
    )


def test_actual_pair_composes_with_script_style_and_preserves_missing_source(original):
    _path, source, _raw = original
    layout = frozen_equation(source)
    old = layout.lines[0]
    styled = replace(old, text="x^{′}6= x", _word_texts=("x^{′}6=", "x"))
    layout = replace(
        layout,
        markdown=styled.text,
        lines=(styled,),
        paragraphs=(core.Paragraph(styled.text, styled.bbox, (styled,)),),
    )
    pairs = ((4521, 4522, "≠"),)
    result = overlays.repair(layout, pairs)
    assert result.markdown == "x^{′}≠ x"
    assert result.lines[0].words[0].text == "x^{′}≠"
    assert Counter(id(g) for group in styled._groups for g in group) == Counter(
        id(g) for group in result.lines[0]._groups for g in group
    )
    assert overlays.repair(result, pairs) is result
    missing = replace(
        styled,
        _groups=tuple(
            tuple(g for g in group if g.index != 4522) for group in styled._groups
        ),
    )
    absent = replace(
        layout,
        lines=(missing,),
        paragraphs=(core.Paragraph(missing.text, missing.bbox, (missing,)),),
    )
    refused = overlays.repair(absent, pairs)
    assert refused.paragraphs is absent.paragraphs and refused.lines is absent.lines
    assert "native_math_overlay_unapplied" in refused.warnings
    assert "native_math_overlay_restored" not in refused.warnings


def test_actual_overlay_scan_limit_keeps_original_presentation(monkeypatch, original):
    layout = frozen_equation(original[1])
    monkeypatch.setattr(overlays, "MAX_SCAN_GLYPHS", 1)
    memo = {}
    result = overlays.repair(layout, ((4521, 4522, "≠"),), memo)
    assert result.paragraphs is layout.paragraphs and result.lines is layout.lines
    assert memo["native_math_overlay_work"]["applied"] == ()
    assert memo["native_math_overlay_work"]["limited"]
    assert "native_math_overlay_limit_exceeded" in result.warnings


def test_text_only_native_analysis_presents_the_original_overlay_without_ocr(
    monkeypatch, original
):
    monkeypatch.setattr(structure, "repair", lambda _page, layout, **_kwargs: layout)

    def forbidden(*_args, **_kwargs):
        raise AssertionError("native overlay analysis started OCR")

    monkeypatch.setattr(_ocr, "run_bounded", forbidden)
    monkeypatch.setattr(_process, "run_bounded", forbidden)
    with sailing_pdf.open(
        original[0], settings=sailing_pdf.Settings(ocr="off")
    ) as document:
        page = document._load(2, text_only=True)
        try:
            result = core.analyze_page(page, 3, document.settings)
            assert "x′≠ x" in result.markdown
            assert any(
                word.text == "x′≠" for line in result.lines for word in line.words
            )
            assert "native_math_overlay_restored" in result.warnings
        finally:
            page.close()
