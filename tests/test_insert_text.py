# SPDX-License-Identifier: Apache-2.0
"""Regression tests for document-scoped fonts and insert_text failures."""
import ctypes
import io
from pathlib import Path

import pytest
import reportlab
from pypdf import PdfReader
from reportlab.pdfgen.canvas import Canvas

import sailing_pdf
from sailing_pdf._engine import TEXT_EDITING, pdfium_raw as raw


def _source():
    buffer = io.BytesIO()
    canvas = Canvas(buffer)
    for _ in range(2):
        canvas.showPage()
    canvas.save()
    return buffer.getvalue()


def _font():
    return Path(reportlab.__file__).parent / "fonts" / "Vera.ttf"


def _font_programs(reader):
    streams = {}
    for page in reader.pages:
        for resource in page["/Resources"]["/Font"].values():
            font = resource.get_object()
            if font["/Subtype"] != "/Type0":
                continue
            descriptor = font["/DescendantFonts"][0].get_object()["/FontDescriptor"]
            stream = descriptor.raw_get("/FontFile2")
            streams[stream.idnum] = stream.get_object().get_data()
    return streams


def test_insertions_share_one_font_subset_across_pages_and_saves(tmp_path):
    font = _font()
    alias = tmp_path / "same-font.ttf"
    alias.write_bytes(font.read_bytes())
    with sailing_pdf.open(_source()) as doc:
        doc[0].insert_text((30, 60), "Café", fontfile=font)
        first = PdfReader(io.BytesIO(doc.tobytes()))
        doc[0].insert_text((30, 90), "Øresund", fontfile=alias, fontsize=15)
        doc[1].insert_text((30, 60), "Jalapeño", fontfile=font)
        target = tmp_path / "result.pdf"
        doc.save(target)

    reader = PdfReader(target)
    assert first.pages[0].extract_text() == "Café"
    assert [page.extract_text().splitlines() for page in reader.pages] == [
        ["Café", "Øresund"], ["Jalapeño"],
    ]
    program, = _font_programs(reader).values()
    if hasattr(raw, "FPDF_SUBSET_NEW_FONTS"):
        assert len(program) < len(font.read_bytes()) / 2


@pytest.mark.skipif(not TEXT_EDITING, reason="requires the sailing text editing engine")
def test_insert_text_reuses_font_after_a_text_replacement():
    with sailing_pdf.open(_source()) as doc:
        doc[0].insert_text((30, 60), "Alpha", fontfile=_font())
        assert doc[0].replace_text("Alpha", "Bravo")
        doc[1].insert_text((30, 60), "Jalapeño", fontfile=_font())
        reader = PdfReader(io.BytesIO(doc.tobytes()))
    assert [page.extract_text() for page in reader.pages] == ["Bravo", "Jalapeño"]
    assert len(_font_programs(reader)) == 1


def test_rejected_line_releases_objects_and_leaves_no_partial_text(monkeypatch):
    insert = raw.FPDFPage_InsertObject
    destroy = raw.FPDFPageObj_Destroy
    destroyed = set()
    calls = 0

    def destroy_once(obj):
        address = ctypes.cast(obj, ctypes.c_void_p).value
        assert address not in destroyed
        destroyed.add(address)
        destroy(obj)

    def reject_second(page, obj):
        nonlocal calls
        calls += 1
        if calls == 2:
            destroy_once(obj)  # PDFium takes ownership even on failure.
            return False
        return insert(page, obj)

    with sailing_pdf.open(_source()) as doc:
        with monkeypatch.context() as patch:
            patch.setattr(raw, "FPDFPage_InsertObject", reject_second)
            patch.setattr(raw, "FPDFPageObj_Destroy", destroy_once)
            with pytest.raises(ValueError, match="text_object_failed"):
                doc[0].insert_text((30, 60), "Partial\nRejected")
        doc[0].insert_text((30, 60), "Retry")
        reader = PdfReader(io.BytesIO(doc.tobytes()))
    assert len(destroyed) == 2
    assert reader.pages[0].extract_text() == "Retry"
