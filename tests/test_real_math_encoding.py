# SPDX-License-Identifier: Apache-2.0
"""Actual missing-Unicode math font and bounded metadata failure guards."""

import ctypes
import hashlib
import json
from pathlib import Path

import pytest
import sailing_pdf
from sailing_pdf import _native_math_encoding as mapping, _ocr, _process
from sailing_pdf import _native_math_shapes as shapes
from sailing_pdf import _native_inline_scripts as scripts
from sailing_pdf import _native_math_structure as structure
from sailing_pdf import paper_columnfix as core
from cache_files import cached

ROOT = Path(__file__).resolve().parents[1]
CHANGED = (2691, 4476, 4504)


@pytest.fixture(scope="module")
def original():
    source = json.loads((ROOT / "docs/web-real-two-column-after.json").read_text())
    path = cached("web-real-corpus/dino-iccv2021.pdf")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == source["input_sha256"]
    return path, source


@pytest.fixture(scope="module")
def borrowed_textpage(original):
    path, source = original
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


def test_actual_public_math_symbols_use_one_embedded_font_read(
    monkeypatch, original, record_testsuite_property
):
    path, before = original
    reads = []
    original_read = mapping.raw.FPDFFont_GetFontData

    def read(font, buffer, length, out_length):
        reads.append(length)
        return original_read(font, buffer, length, out_length)

    def forbidden(*args, **kwargs):
        raise AssertionError("font encoding restoration started OCR")

    monkeypatch.setattr(mapping.raw, "FPDFFont_GetFontData", read)
    monkeypatch.setattr(_process, "run_bounded", forbidden)
    monkeypatch.setattr(_ocr, "run_bounded", forbidden)
    # This snapshot isolates encoding conservation. The later inline-script
    # grouping intentionally changes five words and has its own public test.
    monkeypatch.setattr(scripts, "repair", lambda layout, *_args, **_kwargs: layout)
    monkeypatch.setattr(mapping, "_PRIME_CODES", frozenset())
    monkeypatch.setattr(mapping, "_OVERLAY_CODES", frozenset())
    monkeypatch.setattr(structure, "repair", lambda _page, layout, **_kwargs: layout)
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document[2]
        result = page.extract()
        glyphs, chars = page._memo["prepared"]
        changes = [
            (g.index, old[1], g.char)
            for g, old in zip(glyphs, before["glyphs"])
            if g.char != old[1]
        ]
        assert changes == [(2691, "P", "∑"), (4476, "X", "∑"), (4504, "X", "∑")]
        assert [(g.index, g.x0, g.y0, g.x1, g.y1, g.upright) for g in glyphs] == [
            (row[0], *row[2:]) for row in before["glyphs"]
        ]
        assert reads == [0, 7531]
        work = page._memo["native_font_mapping_work"]
        assert {
            k: work[k] for k in ("probes", "fonts", "font_bytes", "changed")
        } == dict(probes=16, fonts=1, font_bytes=7531, changed=CHANGED)
        assert work["shape_renders"] == 3
        assert 0 < work["shape_raster_work"] <= shapes.MAX_RASTER_WORK
        assert result.text.count("∑") == 3
        assert "native_math_mapping_restored" in result.diagnostics.warnings
        boxes = {tuple(row[2:6]) for row in before["glyphs"] if row[0] in CHANGED}
        expected = [
            (*word[:4], "∑" if tuple(word[:4]) in boxes else word[4])
            for word in before["words"]
        ]
        # The row-order fix reads the subscript row of Eq. (1) left to right: θs (under
        # g, x 178) before s (after τ, x 218); the snapshot has them the other way round
        # (centres 0.27 pt apart; docs/row-order-fix-2026-11-11.md).
        k = next(k for k, word in enumerate(expected) if (round(word[0], 2), word[4]) == (218.4, "s"))
        assert (round(expected[k + 1][0], 2), expected[k + 1][4]) == (177.95, "θs")
        expected[k], expected[k + 1] = expected[k + 1], expected[k]
        assert [tuple(word[:5]) for word in page.get_text("words")] == expected
        old_code = next(
            b["text"] for b in before["blocks"] if b["markdown"].startswith("```\n")
        )
        assert (
            next(b.content for b in result.blocks if b.markdown.startswith("```\n"))
            == old_code
        )
        record_testsuite_property("restored_symbols", len(changes))
        record_testsuite_property("font_data_bytes", work["font_bytes"])
        record_testsuite_property("font_data_calls", len(reads))
        record_testsuite_property("shape_renders", work["shape_renders"])
        record_testsuite_property("shape_raster_work", work["shape_raster_work"])


def test_native_analysis_exposes_confirmed_font_mapping_warning(
    borrowed_textpage, original
):
    textpage, source = borrowed_textpage
    restored = mapping.restore(textpage, prepared(source))
    path, _ = original
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document._load(2)
        try:
            result = core.analyze_page(page, 3, document.settings, prepared=restored)
            assert "native_math_mapping_restored" in result.warnings
            assert result.markdown.count("∑") == 3
        finally:
            page.close()


def test_default_auto_mode_restores_math_without_starting_ocr(monkeypatch, original):
    def forbidden(*args, **kwargs):
        raise AssertionError("complete native math page unnecessarily started OCR")

    monkeypatch.setattr(_process, "run_bounded", forbidden)
    monkeypatch.setattr(_ocr, "run_bounded", forbidden)
    path, _source = original
    with sailing_pdf.open(
        path, settings=sailing_pdf.Settings(ocr="auto", ocr_languages="eng")
    ) as document:
        result = document[2].extract()
        assert result.text.count("∑") == 3
        assert "native_math_mapping_restored" in result.diagnostics.warnings
        assert "ocr_applied" not in result.diagnostics.warnings


@pytest.mark.parametrize(
    "case", ["valid_unicode", "not_embedded", "font_too_large", "metadata_failure"]
)
def test_actual_font_metadata_guards_keep_original_glyphs(
    monkeypatch, borrowed_textpage, case
):
    textpage, source = borrowed_textpage
    before = prepared(source)
    if case == "valid_unicode":
        monkeypatch.setattr(mapping.raw, "FPDFText_HasUnicodeMapError", lambda *_: 0)
    elif case == "not_embedded":
        monkeypatch.setattr(mapping.raw, "FPDFFont_GetIsEmbedded", lambda *_: 0)

    def read(_font, buffer, length, out_length):
        if case in ("valid_unicode", "not_embedded"):
            pytest.fail("unnecessary font allocation")
        assert buffer is None and length == 0
        if case == "metadata_failure":
            return 0
        ctypes.cast(out_length, ctypes.POINTER(ctypes.c_size_t)).contents.value = (
            mapping.MAX_FONT_BYTES + 1
        )
        return 1

    monkeypatch.setattr(mapping.raw, "FPDFFont_GetFontData", read)
    result = mapping.restore(textpage, before)
    assert result[0] is before[0] and result[1] is before[1]
    if case == "valid_unicode":
        assert result is before
    else:
        suffix = {
            "not_embedded": "uncertain",
            "font_too_large": "limit_exceeded",
            "metadata_failure": "failed",
        }[case]
        assert result.font_mapping_info["warnings"] == (
            "native_math_mapping_" + suffix,
        )
        assert result.font_mapping_info["changed"] == ()
    assert textpage.count_chars() > 0


def test_original_font_encoding_rejects_ambiguous_or_executable_redefinitions():
    metadata = json.loads((ROOT / "docs/web-real-math-font-metadata.json").read_text())
    header = (
        metadata["records"][0]["font_header"]
        .split("currentfile eexec")[0]
        .encode("latin1")
    )
    data = header + b"currentfile eexec"
    assert mapping.encoding(data) == {80: "summationtext", 88: "summationdisplay"}
    duplicate = data.replace(
        b"dup 88 /summationdisplay put", b"dup 88 /summationdisplay put\ndup 88 /X put"
    )
    executable = data.replace(b"readonly def", b"256 array copy readonly def")
    assert mapping.encoding(duplicate) is None
    assert mapping.encoding(executable) is None
    long_invalid = data.replace(
        b"readonly def", b" " * 4096 + b"not_an_encoding readonly def"
    )
    assert mapping.encoding(long_invalid) is None


def test_actual_ordinary_p_ink_cannot_confirm_a_math_encoding(
    monkeypatch, borrowed_textpage
):
    from contextlib import closing
    from sailing_pdf import _native_mapping

    textpage, source = borrowed_textpage
    monkeypatch.setattr(mapping, "_PRIME_CODES", frozenset())
    monkeypatch.setattr(mapping, "_OVERLAY_CODES", frozenset())
    before = prepared(source)
    ordinary = mapping.raw.FPDFText_GetTextObject(textpage.raw, 4529)
    owned = []
    with closing(
        _native_mapping._object_ink(textpage.page, ordinary, shapes.MAX_RASTER_WORK)
    ) as ink:

        def wrong_ink(*_args):
            result = ink.copy()
            owned.append(result)
            return result

        monkeypatch.setattr(_native_mapping, "_object_ink", wrong_ink)
        result = mapping.restore(textpage, before)
    assert result[0] is before[0] and result[1] is before[1]
    assert result.font_mapping_info["changed"] == ()
    assert result.font_mapping_info["warnings"] == ("native_math_mapping_uncertain",)
    assert len(owned) == 3
    for image in owned:
        with pytest.raises(ValueError):
            image.getpixel((0, 0))


@pytest.mark.parametrize(
    "case", ["text_run", "large_template", "font_unavailable", "render_limit"]
)
def test_actual_math_shape_guards_preserve_source(monkeypatch, borrowed_textpage, case):
    from PIL import ImageFont

    textpage, source = borrowed_textpage
    before = prepared(source)
    expected = "uncertain"
    if case == "text_run":
        monkeypatch.setattr(mapping.raw, "FPDFTextObj_GetText", lambda *_: 8)
    elif case == "large_template":
        expected = "limit_exceeded"
        monkeypatch.setattr(
            ImageFont.FreeTypeFont, "getbbox", lambda *_: (0, 0, 257, 64)
        )

        def forbidden(*_args, **_kwargs):
            pytest.fail("oversize template allocated before admission")

        monkeypatch.setattr(ImageFont.FreeTypeFont, "getmask", forbidden)
    elif case == "font_unavailable":
        expected = "failed"

        def unavailable(*_args, **_kwargs):
            raise OSError("FreeType Type 1 support unavailable")

        monkeypatch.setattr(ImageFont, "truetype", unavailable)
    else:
        expected = "limit_exceeded"
        monkeypatch.setattr(shapes, "MAX_RENDERS", 1)
    result = mapping.restore(textpage, before)
    assert result[0] is before[0] and result[1] is before[1]
    info = result.font_mapping_info
    assert info["changed"] == ()  # Even a verified prefix is rolled back on a limit.
    assert info["warnings"] == ("native_math_mapping_" + expected,)
    assert info["shape_renders"] == (1 if case == "render_limit" else 0)
    assert textpage.count_chars() > 0
