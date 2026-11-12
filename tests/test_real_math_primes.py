# SPDX-License-Identifier: Apache-2.0
"""Real Type 1 prime glyphs, ordinary zeros and additive recovery budgets."""

import ctypes
import hashlib
import json
from pathlib import Path

import pytest
import sailing_pdf
from sailing_pdf import _native_math_encoding as mapping, _native_math_shapes as shapes
from sailing_pdf import _ocr, _process, paper_columnfix as core
from sailing_pdf import _native_math_structure as structure
from cache_files import cached

ROOT = Path(__file__).resolve().parents[1]
PRIMES = (4510, 4518, 4542)
SUMS = (2691, 4476, 4504)


@pytest.fixture(scope="module")
def original():
    before = json.loads(
        (ROOT / "docs/web-real-two-column-inline-breaks.json").read_text()
    )
    raw = json.loads((ROOT / "docs/web-real-two-column-after.json").read_text())
    path = cached("web-real-corpus/dino-iccv2021.pdf")
    assert (
        hashlib.sha256(path.read_bytes()).hexdigest()
        == before["input_sha256"]
        == raw["input_sha256"]
    )
    return path, before, raw


@pytest.fixture(scope="module")
def borrowed(original):
    path, _before, source = original
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document._load(2)
        try:
            textpage = page.get_textpage()
            try:
                yield textpage, source
            finally:
                textpage.close()
        finally:
            page.close()


def prepared(source):
    return [core.Glyph(*row) for row in source["glyphs"]], list(source["raw_chars"])


def test_original_math_primes_change_only_failed_zeros_without_ocr(
    monkeypatch, original
):
    path, before, _raw = original
    monkeypatch.setattr(mapping, "_OVERLAY_CODES", frozenset())
    monkeypatch.setattr(structure, "repair", lambda _page, layout, **_kwargs: layout)

    def forbidden(*_args, **_kwargs):
        raise AssertionError("native prime restoration started OCR")

    monkeypatch.setattr(_ocr, "run_bounded", forbidden)
    monkeypatch.setattr(_process, "run_bounded", forbidden)
    with sailing_pdf.open(
        path, settings=sailing_pdf.Settings(ocr="auto", ocr_languages="eng")
    ) as document:
        page = document[2]
        result = page.extract()
        glyphs, chars = page._memo["prepared"]
        changes = [
            (g.index, old[1], g.char)
            for g, old in zip(glyphs, before["glyphs"])
            if g.char != old[1]
        ]
        assert changes == [(i, "0", "′") for i in PRIMES]
        assert result.text.count("′") == 3
        assert result.text.count("∑") == 3
        assert [(g.index, g.x0, g.y0, g.x1, g.y1, g.upright) for g in glyphs] == [
            (row[0], *row[2:]) for row in before["glyphs"]
        ]
        assert [
            i for i, (a, b) in enumerate(zip(chars, before["raw_chars"])) if a != b
        ] == list(PRIMES)
        assert len([g for g in glyphs if g.char == "0"]) == 5
        work = page._memo["native_font_mapping_work"]
        assert work["changed"] == tuple(sorted((*SUMS, *PRIMES)))
        assert work["shape_renders"] == 6
        assert work["font_bytes"] == 7531 + 7297 + 8015
        assert work["shape_raster_work"] <= shapes.MAX_RASTER_WORK
        words = page.get_text("words")
        assert len(words) == len(before["words"])
        boxes = [row[2:6] for row in before["glyphs"] if row[0] in PRIMES]
        expected = []
        for word in before["words"]:
            contains = any(
                word[0] <= box[0]
                and word[1] <= box[1]
                and word[2] >= box[2]
                and word[3] >= box[3]
                for box in boxes
            )
            expected.append(
                (*word[:4], word[4].replace("0", "′") if contains else word[4])
            )
        # The row-order fix reads the subscript row of Eq. (1) left to right: θs (under
        # g, x 178) before s (after τ, x 218); the snapshot has them the other way round
        # (centres 0.27 pt apart; docs/row-order-fix-2026-11-11.md).
        k = next(k for k, word in enumerate(expected) if (round(word[0], 2), word[4]) == (218.4, "s"))
        assert (round(expected[k + 1][0], 2), expected[k + 1][4]) == (177.95, "θs")
        expected[k], expected[k + 1] = expected[k + 1], expected[k]
        assert [tuple(word[:5]) for word in words] == expected
        old_code = next(
            b["text"] for b in before["blocks"] if b["markdown"].startswith("```\n")
        )
        assert (
            next(b.content for b in result.blocks if b.markdown.startswith("```\n"))
            == old_code
        )
        assert "global views, x_{1}^{g} and x_{2}^{g} and several" in result.text


@pytest.mark.parametrize(
    "case", ["raster_limit", "prime_probe_limit", "prime_font_failure"]
)
def test_optional_prime_failure_preserves_confirmed_original_sums(
    monkeypatch, borrowed, case
):
    textpage, source = borrowed
    monkeypatch.setattr(mapping, "_OVERLAY_CODES", frozenset())
    before = prepared(source)
    expected = None
    if case == "raster_limit":
        monkeypatch.setattr(shapes, "MAX_RENDERS", 3)
        expected = "native_math_mapping_limit_exceeded"
        template = shapes.ShapeVerifier._template

        def admitted(self, key, data, char):
            assert char != "0", (
                "prime mask allocated after shared raster allowance exhausted"
            )
            return template(self, key, data, char)

        monkeypatch.setattr(shapes.ShapeVerifier, "_template", admitted)
    elif case == "prime_probe_limit":
        monkeypatch.setattr(mapping, "MAX_PRIME_PROBES", 3)
    else:
        expected = "native_math_mapping_failed"
        obj = mapping.raw.FPDFText_GetTextObject(textpage.raw, PRIMES[0])
        prime_font = ctypes.cast(
            mapping.raw.FPDFTextObj_GetFont(obj), ctypes.c_void_p
        ).value
        original_read = mapping.raw.FPDFFont_GetFontData

        def read(font, *args):
            if ctypes.cast(font, ctypes.c_void_p).value == prime_font:
                return 0
            return original_read(font, *args)

        monkeypatch.setattr(mapping.raw, "FPDFFont_GetFontData", read)
    after = mapping.restore(textpage, before)
    info = after.font_mapping_info
    assert info["changed"] == SUMS
    assert [(g.index, g.char) for g in after[0] if g.index in SUMS] == [
        (i, "∑") for i in SUMS
    ]
    assert all(g.char == "0" for g in after[0] if g.index in PRIMES)
    assert info["shape_renders"] == 3
    if expected:
        assert info["warnings"] == ("native_math_mapping_restored", expected)
    else:
        assert info["warnings"] == ("native_math_mapping_restored",)
        assert info["prime_probes"] == 3
    assert textpage.count_chars() > 0


def test_original_digit_zero_ink_cannot_confirm_prime_encoding(monkeypatch, borrowed):
    from contextlib import closing
    import math
    from PIL import Image
    from sailing_pdf import _native_mapping

    textpage, source = borrowed
    monkeypatch.setattr(mapping, "_OVERLAY_CODES", frozenset())
    normal = next(row for row in source["glyphs"] if row[0] == 2739)
    with closing(
        Image.open(ROOT / "docs/assets/dino-iccv2021-page3-original.png")
    ) as page_image:
        sx, sy = page_image.width / 612, page_image.height / 792
        box = (
            math.floor(normal[2] * sx),
            math.floor(normal[3] * sy),
            math.ceil(normal[4] * sx),
            math.ceil(normal[5] * sy),
        )
        with closing(page_image.convert("L")) as gray, closing(gray.crop(box)) as zero:
            assert zero.getextrema()[0] < 128
            original_ink = _native_mapping._object_ink
            keys = {
                ctypes.cast(
                    mapping.raw.FPDFText_GetTextObject(textpage.raw, i), ctypes.c_void_p
                ).value
                for i in PRIMES
            }
            owned = []

            def wrong_ink(page, obj, budget, scale=3):
                if ctypes.cast(obj, ctypes.c_void_p).value in keys:
                    result = zero.copy()
                    owned.append(result)
                    return result
                return original_ink(page, obj, budget, scale)

            monkeypatch.setattr(_native_mapping, "_object_ink", wrong_ink)
            after = mapping.restore(textpage, prepared(source))
    assert after.font_mapping_info["changed"] == SUMS
    assert after.font_mapping_info["warnings"] == (
        "native_math_mapping_restored",
        "native_math_mapping_uncertain",
    )
    assert len(owned) == 3
    for image in owned:
        with pytest.raises(ValueError):
            image.getpixel((0, 0))


def test_text_only_original_primes_use_current_owner_and_high_resolution(
    monkeypatch, original
):
    from sailing_pdf.extraction import extract_page

    def forbidden(*_args, **_kwargs):
        raise AssertionError("text-only prime repair started OCR")

    monkeypatch.setattr(_ocr, "run_bounded", forbidden)
    monkeypatch.setattr(_process, "run_bounded", forbidden)
    path, _before, _raw = original
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        result = extract_page(document, 2, tables=False)
        assert result.text.count("′") == 3
        assert result.text.count("∑") == 3
        assert "global views, x_{1}^{g} and x_{2}^{g} and several" in result.text
