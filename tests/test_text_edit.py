# SPDX-License-Identifier: Apache-2.0
"""Saved content, geometry and rendering for existing-text edits."""
from __future__ import annotations

import io
import math
import os
import re
import subprocess
import sys
from contextlib import closing

import pytest
from PIL import ImageChops
from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, NameObject, RectangleObject
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

import sailing_pdf as pdf
from sailing_pdf import _engine, _text_edit
from sailing_pdf._content_ops import rewrite
from sailing_pdf.paper_columnfix import _load_page

from builders import korean_font


edit_engine = pytest.mark.skipif(not _engine.TEXT_EDITING,
                                 reason="requires the bundled PDFium text editing patch")


def _stream(writer, data, entries=None):
    stream = DecodedStreamObject()
    stream.set_data(data)
    if entries:
        stream.update(entries)
    return writer._add_object(stream)


def _fixture(*pages, shared=False, rotate=0, form=False, encoding="/WinAnsiEncoding",
             bookmark=False):
    writer = PdfWriter()
    names = NameObject
    font = writer._add_object(DictionaryObject({
        names("/Type"): names("/Font"), names("/Subtype"): names("/Type1"),
        names("/BaseFont"): names("/Helvetica"), names("/Encoding"): names(encoding),
    }))
    resources = DictionaryObject({names("/Font"): DictionaryObject({names("/F1"): font})})
    if form:
        xobject = _stream(writer, b"BT /F1 18 Tf 30 100 Td (XXXX) Tj ET", {
            names("/Type"): names("/XObject"), names("/Subtype"): names("/Form"),
            names("/BBox"): RectangleObject((0, 0, 350, 240)),
            names("/Resources"): resources.clone(writer),
        })
        resources[names("/XObject")] = DictionaryObject({names("/Inside"): xobject})
    resource_ref = writer._add_object(resources)
    shared_content = None
    for parts in pages:
        page = writer.add_blank_page(350, 240)
        page[names("/Resources")] = resource_ref
        if rotate:
            page.rotate(rotate)
        if shared_content is None or not shared:
            if isinstance(parts, bytes):
                shared_content = _stream(writer, parts)
            else:
                shared_content = writer._add_object(ArrayObject([_stream(writer, part) for part in parts]))
        page[names("/Contents")] = shared_content
    if bookmark:
        writer.add_outline_item("Selected page", 1)
    return writer.write(io.BytesIO())[1].getvalue()


def _streams(data, page=0):
    contents = PdfReader(io.BytesIO(data)).pages[page]["/Contents"]
    if isinstance(contents, ArrayObject):
        return [stream.get_object().get_data() for stream in contents]
    return [contents.get_data()]


def _shown_strings(data, page=0):
    parsed = PdfReader(io.BytesIO(data)).pages[page].get_contents()
    for operands, operator in parsed.operations:
        if operator not in (b"Tj", b"TJ", b"'", b'"'):
            continue
        values = operands[0] if operator == b"TJ" else [operands[-1]]
        yield b"".join(item.original_bytes for item in values if hasattr(item, "original_bytes"))


def _pixels(page):
    with page.get_pixmap(dpi=72) as picture:
        return picture.to_pil().copy()


def _changed_pixels_only_near(before, after, box, *, changed=True):
    diff = ImageChops.difference(before, after).getbbox()
    if not changed:
        assert diff is None
        return
    assert diff
    left, top, right, bottom = diff
    assert left >= math.floor(box.x0 - 2) and top >= math.floor(box.y0 - 2)
    assert right <= math.ceil(box.x1 + 2) and bottom <= math.ceil(box.y1 + 2)


def _same_box(before, after):
    assert (before.x0, before.y0, before.x1, before.y1) == pytest.approx(
        (after.x0, after.y0, after.x1, after.y1), abs=0.01)


def _without_save_id(data):
    # The non-incremental writer generates a random trailer ID for these fixtures.
    objects, trailer = data.rsplit(b"trailer", 1)
    return objects + re.sub(rb"/ID\s*\[<[\dA-F]+><[\dA-F]+>\]", b"", trailer)


def test_rewriter_preserves_codes_and_displacements():
    assert rewrite(rb"[(\101(B)\)C) -.5 <4 4 5> +1] TJ", 2,
                   [(bytes([code]), 500.25) for code in b"A(B))CDP"], {2, 5, 6}) == (
        b"[<4128> -500.25 <2929> -1001 <50> +1] TJ"
    )
    assert rewrite(b"2 1 (A\\\r\nB) \"", 4, [(b"A", 500), (b"B", 510)], {0, 1}) == (
        b"2 Tw 1 Tc T* [-1010] TJ"
    )
    with pytest.raises(ValueError, match="text_code_mapping_failed"):
        rewrite(b"(abc) Tj", 1, [(b"x", 500)], {0})


@pytest.mark.parametrize("operator", [
    b"(XXXX) Tj", b"[(XX) -15 <5858>] TJ", b"(XXXX) '", b"0.8 0.4 (XXXX) \"",
], ids=["Tj", "TJ", "quote", "double-quote"])
@edit_engine
def test_replace_operator_keeps_other_bytes_glyphs_and_pixels(operator):
    prefix = b"q 0 0 1 RG 5 200 100 20 re S\nBT /F1 18 Tf 24 TL 35 150 Td\n% start\n"
    suffix = b"\n( Marker) Tj\nET Q % untouched\n"
    data = _fixture(prefix + operator + suffix)
    with pdf.open(data) as doc:
        page = doc[0]
        box, = page.search_for("xxxx")
        marker, = page.search_for("Marker")
        before = _pixels(page)
        assert "XXXX" in page.get_text()
        match, = page.replace_text("XXXX", "ZZZZ")
        assert isinstance(match, pdf.Replacement)
        assert (match.old, match.new, match.fallback, match.scale, match.visible) == (
            "XXXX", "ZZZZ", False, 1.0, True)
        assert match.rect == box
        assert "ZZZZ" in page.get_text()
        after = doc.tobytes()
    old, appended = _streams(after)
    assert old.startswith(prefix) and old.endswith(suffix)
    assert appended and all(b"XXXX" not in value for value in _shown_strings(after))
    with pdf.open(after) as saved:
        page = saved[0]
        _same_box(marker, page.search_for("Marker")[0])
        _changed_pixels_only_near(before, _pixels(page), box)
        assert "XXXX" not in page.get_text("raw") and "ZZZZ" in page.get_text("raw")


@edit_engine
def test_selected_pages_isolate_shared_stream_and_resources():
    image = b"q 1 0 0 1 5 220 cm BI /W 1 /H 1 /BPC 8 /CS /G ID \xff EI Q\n"
    line = b"BT /F1 18 Tf 30 130 Td % (ignore) Tj\n(XXXX Marker) Tj ET\n"
    data = _fixture((image, line), (image, line), (image, line), shared=True, bookmark=True)
    with pdf.open(data) as doc:
        page = doc[1]
        result = doc.replace_text("XXXX", "ZZZZ", pages=[1, -2, 1])
        assert list(result) == [1]
        assert "ZZZZ" in page.get_text("raw")
        assert "XXXX" in doc[0].get_text("raw")
        assert doc.get_toc() == [[1, "Selected page", 2]]
        after = doc.tobytes()
        assert list(doc.replace_text("XXXX", "ZZZZ")) == [0, 2]
        assert doc.replace_text("XXXX", "ZZZZ", pages=0) == {}
    assert _streams(after, 0) == _streams(after, 2) == [image, line]
    first, changed, appended = _streams(after, 1)
    assert first == image and b"% (ignore) Tj\n" in changed and appended
    assert all(b"XXXX" not in value for value in _shown_strings(after, 1))


@edit_engine
def test_source_spans_after_inline_image_and_text_only_guard():
    image = b"q BI /W 1 /H 1 /BPC 8 /CS /G ID \xff EI Q\n"
    text = b"BT /F1 18 Tf 30 100 Td\n% before\n(XXXX) % between\nTj ET\n"
    data = _fixture((image, text))
    with pdf.open(data) as doc:
        with closing(doc._pdf[0]) as page:
            obj = next(o for o in page.get_objects(max_depth=1)
                       if o.type == _engine.pdfium_raw.FPDF_PAGEOBJ_TEXT)
            stream, start, end, operator = _text_edit._span(obj)
            assert (stream, operator, text[start:end]) == (1, 1, b"(XXXX) % between\nTj")
        with closing(_load_page(doc._pdf, 0, True)) as page, closing(page.get_textpage()) as tp:
            obj = _engine.pdfium_raw.FPDFText_GetTextObject(tp.raw, 0)
            assert obj
            with pytest.raises(ValueError, match="text_source_span_unsupported"):
                _text_edit._span(obj)


@edit_engine
def test_scaled_stroke_rise_spacing_and_rotated_page():
    stream = (b"q 1.25 0 0 0.75 0 0 cm .25 w .25 .125 .625 RG "
              b"BT /F1 20 Tf 2 Tr 75 Tz 2 Ts .25 Tc .5 Tw 1 .125 .125 1 42 130 Tm "
              b"(XXXX Marker) Tj ET Q\n")
    data = _fixture(stream, rotate=90)
    with pdf.open(data) as doc:
        page = doc[0]
        assert page.rotation == 90
        marker, = page.search_for("Marker")
        box, = page.search_for("XXXX")
        before = _pixels(page)
        # With the same code sequence the whole page should render identically,
        # including the part redrawn by the new object.
        assert page.replace_text("XXXX", "XXXX")
        _changed_pixels_only_near(before, _pixels(page), box, changed=False)
        assert page.replace_text("XXXX", "ZZZZ", align="end")
        _same_box(marker, page.search_for("Marker")[0])
        _changed_pixels_only_near(before, _pixels(page), box)


@edit_engine
def test_double_draw_and_invisible_area_deletion():
    source = (b"BT /F1 18 Tf 35 140 Td (XXXX) Tj .5 0 Td (XXXX) Tj ET "
              b"BT /F1 18 Tf 3 Tr 35 100 Td (Ghost) Tj ET\n")
    with pdf.open(_fixture(source)) as doc:
        page = doc[0]
        before = _pixels(page)
        assert len(page.search_for("XXXX")) == 1
        assert page.delete_text("XXXX") == 4
        assert not page.search_for("XXXX")
        assert all(b"XXXX" not in value for value in _shown_strings(doc.tobytes()))
        ghost, = page.search_for("Ghost")
        invisible, = page.replace_text("Ghost", "GHOST", fit="overflow")
        assert invisible.visible is False
        assert page.delete_text(page.search_for("GHOST")[0]) == 5
        assert not page.search_for("Ghost")
        assert ImageChops.difference(before, _pixels(page)).getbbox()
        assert page.delete_text(ghost) == 0


@edit_engine
def test_options_and_atomic_rollback(monkeypatch):
    data = _fixture(b"BT /F1 18 Tf 30 100 Td (xxxx XXX XXXL XXX) Tj ET\n")
    with pdf.open(data) as doc:
        page = doc[0]
        assert len(page.search_for("xxx", whole_word=True)) == 2
        assert page.search_for("xxxx", match_case=True)
        assert page.search_for("XXXX", match_case=True) == []
        before = doc.tobytes()
        with pytest.raises(ValueError, match="replacement_too_wide"):
            page.replace_text("XXX", "Quite long", fit="error")
        with pytest.raises(ValueError, match="glyph_missing"):
            page.replace_text("XXX", "한")
        with pytest.raises(IndexError, match="page_index_out_of_range"):
            doc.replace_text("XXX", "ZZZ", pages=(0, 99))
        assert _without_save_id(doc.tobytes()) == _without_save_id(before)
        box = page.search_for("XXX", whole_word=True)[-1]
        replaced, = page.replace_text("XXX", "ZZZ", area=box, count=1)
        assert replaced.rect == box
        assert len(page.search_for("XXX", whole_word=True)) == 1
        modified = doc.tobytes()

        def fail(*_args):
            raise ValueError("text_edit_verification_failed")

        monkeypatch.setattr(_text_edit, "_verify", fail)
        with pytest.raises(ValueError, match="text_edit_verification_failed"):
            page.replace_text("XXX", "ZZZ", whole_word=True)
        assert _without_save_id(doc.tobytes()) == _without_save_id(modified)


@pytest.mark.parametrize("source, form, old, error", [
    (b"/Inside Do", True, "XXXX", "text_in_form_xobject_unsupported"),
    (b"BT /F1 18 Tf 30 150 Td /Span << /ActualText (XXXX) >> BDC (abcdef) Tj EMC ET",
     False, "XXXX", "actual_text_unsupported"),
    (b"BT /F1 18 Tf 24 TL 30 150 Td (XXXX) Tj (YYYY) ' ET",
     False, "XXXX YYYY", "match_spans_lines"),
], ids=["form", "actual-text", "two-lines"])
@edit_engine
def test_unsupported_matches_are_atomic_across_pages(source, form, old, error):
    first = b"BT /F1 18 Tf 30 120 Td (XXXX YYYY) Tj ET"
    data = _fixture(first, source, form=form)
    with pdf.open(data) as doc:
        before = doc.tobytes()
        assert doc[1].search_for(old)
        with pytest.raises(ValueError, match=error):
            doc.replace_text(old, "ZZZZ")
        assert _without_save_id(doc.tobytes()) == _without_save_id(before)


@edit_engine
def test_korean_subset_and_fallback():
    font = korean_font()
    if font is None:
        pytest.skip("set SAILING_PDF_TEST_FONT to a Korean TrueType font")
    pdfmetrics.registerFont(TTFont("SailingFixtureKorean", str(font)))
    buffer = io.BytesIO()
    writer = canvas.Canvas(buffer, pagesize=(340, 220))
    writer.setFont("SailingFixtureKorean", 18)
    writer.drawString(30, 120, "한글 보고서")
    writer.save()
    with pdf.open(buffer.getvalue()) as doc:
        page = doc[0]
        marker, = page.search_for("보고서")
        assert page.replace_text("한글", "글한")[0].fallback is False
        assert page.replace_text("글한", "문서", fontfile=font)[0].fallback is True
        _same_box(marker, page.search_for("보고서")[0])
        with pdf.open(doc.tobytes()) as saved:
            assert "문서" in saved[0].get_text("raw") and "한글" not in saved[0].get_text("raw")


@edit_engine
def test_split_operator_match_and_partial_ligature():
    source = b"BT /F1 18 Tf 30 100 Td (X) Tj (XXX) Tj ( Marker \\256 End) Tj ET"
    with pdf.open(_fixture(source, encoding="/StandardEncoding")) as doc:
        page = doc[0]
        marker, = page.search_for("Marker")
        end, = page.search_for("End")
        assert page.replace_text("XXXX", "ZZZZ")
        assert page.delete_text("i") == 1
        assert page.search_for("f") and not page.search_for("fi")
        _same_box(marker, page.search_for("Marker")[0])
        _same_box(end, page.search_for("End")[0])
        assert b"\xae" not in b"".join(_shown_strings(doc.tobytes()))


@edit_engine
def test_type3_can_be_deleted_and_vertical_cid_is_rejected(tmp_path):
    from test_engine_parity import cjk_cid, content_streams

    with pdf.open(content_streams(tmp_path / "type3.pdf")) as doc:
        page = doc[0]
        with pytest.raises(ValueError, match="type3_font_replacement_unsupported"):
            page.replace_text("ABCAB", "CAB")
        assert page.delete_text("ABCAB") == 5
        assert not page.search_for("ABCAB")

    with pdf.open(cjk_cid(tmp_path / "vertical.pdf")) as doc:
        page = doc[1]
        assert page.search_for("縦書")
        with pytest.raises(ValueError, match="vertical_text_unsupported"):
            page.delete_text("縦書")


def test_fallback_reports_missing_editing_capability(tmp_path):
    pytest.importorskip("pypdfium2")
    source = tmp_path / "source.pdf"
    source.write_bytes(_fixture(b"BT /F1 18 Tf 35 100 Td (XXXX) Tj ET"))
    program = """
import sys
import sailing_pdf as pdf
assert pdf.engine_info()["text_editing"] is False
with pdf.open(sys.argv[1]) as doc:
    page = doc[0]
    for method, args in [(page.search_for, ("XXXX",)), (page.delete_text, ("XXXX",)),
                         (page.replace_text, ("XXXX", "ZZZZ")), (doc.replace_text, ("XXXX", "ZZZZ"))]:
        try:
            method(*args)
        except ValueError as error:
            assert str(error) == "text_editing_needs_sailing_engine"
        else:
            raise AssertionError(method)
"""
    run = subprocess.run([sys.executable, "-c", program, str(source)], capture_output=True, text=True,
                         env=dict(os.environ, SAILING_PDF_ENGINE="pypdfium2"), timeout=30)
    assert run.returncode == 0, run.stderr
