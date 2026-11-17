# SPDX-License-Identifier: Apache-2.0
"""Editing: page structure, merging, annotations, text and images on synthetic PDFs."""
import io

import pytest
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

import sailing_pdf
from builders import paper, single_column


def labelled(path, labels, rotate=0):
    document = canvas.Canvas(str(path), pagesize=A4)
    for label in labels:
        if rotate:
            document.setPageRotation(rotate)
        document.setFont("Helvetica", 14)
        document.drawString(72, 500, f"Page label {label}")  # inside portrait and landscape
        document.showPage()
    document.save()
    return path


def first_lines(doc):
    return [(doc[i].get_text().splitlines() or [""])[0] for i in range(len(doc))]


def test_merge_move_delete_and_new_page_round_trip(tmp_path):
    a = labelled(tmp_path / "a.pdf", "AB")
    b = labelled(tmp_path / "b.pdf", "XYZ")
    with sailing_pdf.open(a) as doc:
        doc.insert_pdf(b, from_page=2, to_page=1, start_at=1)    # reversed, inserted after A
        assert first_lines(doc) == ["Page label A", "Page label Z", "Page label Y", "Page label B"]
        with sailing_pdf.open(b) as other:
            doc.insert_pdf(other, from_page=0, to_page=0)
        doc.move_page(4, 0)                                       # X before A
        doc.delete_pages([2, 3])
        doc.new_page(width=300, height=200)
        assert first_lines(doc)[:3] == ["Page label X", "Page label A", "Page label B"]
        doc.save(tmp_path / "out.pdf")
        with pytest.raises(FileExistsError):
            doc.save(tmp_path / "out.pdf")
        with pytest.raises(ValueError, match="cannot_overwrite_open_source"):
            doc.save(a, overwrite=True)
        with pytest.raises(ValueError, match="cannot_delete_every_page"):
            doc.delete_pages(range(len(doc)))
    with sailing_pdf.open(tmp_path / "out.pdf") as saved:
        assert len(saved) == 4
        assert first_lines(saved)[:3] == ["Page label X", "Page label A", "Page label B"]
        assert saved[3].rect.x1 == pytest.approx(300) and saved[3].rect.y1 == pytest.approx(200)
    assert first_lines(sailing_pdf.open(a)) == ["Page label A", "Page label B"]  # input unchanged


def test_imported_sources_outlive_the_caller(tmp_path):
    # PDFium may keep referring to the source document's objects after an import.
    target = labelled(tmp_path / "t.pdf", "T")
    source = paper(tmp_path / "s.pdf", pages=2, form=True)
    with sailing_pdf.open(target) as doc:
        with sailing_pdf.open(source.read_bytes()) as other:
            doc.insert_pdf(other)
            count = len(other) + 1
        doc.move_page(2, 0)
        doc[0].extract()
        assert len(sailing_pdf.open(doc.tobytes())) == count


def test_page_references_follow_edits(tmp_path):
    with sailing_pdf.open(labelled(tmp_path / "a.pdf", "AB")) as doc:
        page = doc[0]
        assert "Page label A" in page.get_text()
        page.insert_text((72, 120), "Added note")
        assert "Added note" in page.get_text()                   # cached result discarded
        doc.delete_page(1)
        with pytest.raises(ValueError, match="page_reference_stale"):
            page.extract()
        assert "Added note" in doc[0].get_text()


def test_annotations_use_extraction_coordinates_also_on_rotated_pages(tmp_path):
    for rotation in (0, 90):
        path = labelled(tmp_path / f"r{rotation}.pdf", "A", rotate=rotation)
        with sailing_pdf.open(path) as doc:
            page = doc[0]
            word = next(w for w in page.get_text("words") if w[4] == "label")
            box = sailing_pdf.Box(*word[:4])
            index = page.add_highlight_annot(box, content="checked")
            page.add_rect_annot((10, 10, 60, 40), fill=(0, 0, 1))
            page.add_text_annot((80, 80), "note text")
            page.add_ink_annot([[(20, 300), (60, 320), (100, 300)]])
            found = page.annots()
            assert [a.type for a in found] == ["highlight", "square", "text", "ink"]
            assert found[index].content == "checked"
            assert found[index].rect.x0 == pytest.approx(box.x0, abs=0.01)
            assert found[index].rect.y1 == pytest.approx(box.y1, abs=0.01)
            data = doc.tobytes()
        with sailing_pdf.open(data) as saved:
            found = saved[0].annots()
            assert [a.content for a in found][:3] == ["checked", "", "note text"]
            saved[0].delete_annot(1)
            assert [a.type for a in saved[0].annots()] == ["highlight", "text", "ink"]


def test_annotations_carry_appearance_streams(tmp_path):
    from sailing_pdf._engine import pdfium_raw as raw
    with sailing_pdf.open(labelled(tmp_path / "a.pdf", "A")) as doc:
        doc[0].add_underline_annot([(72, 70, 120, 84), (130, 70, 170, 84)], color=(1, 0, 0))
        data = doc.tobytes()
    with sailing_pdf.open(data) as saved:
        page = saved._pdf[0]
        try:
            annot = raw.FPDFPage_GetAnnot(page.raw, 0)
            try:
                size = raw.FPDFAnnot_GetAP(annot, raw.FPDF_ANNOT_APPEARANCEMODE_NORMAL, None, 0)
            finally:
                raw.FPDFPage_CloseAnnot(annot)
        finally:
            page.close()
    assert size > 2  # every viewer then shows it, not only those that draw missing ones


def test_inserted_text_lands_where_extraction_reports_it(tmp_path):
    for rotation in (0, 90):
        path = labelled(tmp_path / f"t{rotation}.pdf", "A", rotate=rotation)
        with sailing_pdf.open(path) as doc:
            doc[0].insert_text((100, 200), "Inserted\nSecond", fontsize=12, color=(0, 0.5, 0))
            words = {w[4]: w for w in doc[0].get_text("words")}
        assert words["Inserted"][0] == pytest.approx(100, abs=1)
        assert words["Inserted"][1] < 200 < words["Inserted"][3] + 3   # baseline at y=200
        assert words["Second"][1] > words["Inserted"][3]                # next line below


def test_text_needs_a_font_file_outside_latin1_and_inputs_are_checked(tmp_path):
    with sailing_pdf.open(single_column(tmp_path / "a.pdf")) as doc:
        page = doc[0]
        with pytest.raises(ValueError, match="fontfile_required_for_text"):
            page.insert_text((72, 72), "한글")
        for bad in ((10, 10, 5, 20), (0, 0, float("nan"), 1), "rect"):
            with pytest.raises(ValueError, match="invalid_rect"):
                page.add_highlight_annot(bad)
        with pytest.raises(ValueError, match="invalid_color"):
            page.add_rect_annot((0, 0, 10, 10), color=(2, 0, 0))
        with pytest.raises(ValueError, match="invalid_rotation"):
            page.set_rotation(45)
        with pytest.raises(IndexError):
            doc.insert_pdf(single_column(tmp_path / "b.pdf"), from_page=5)
        assert page.annots() == []
        page.set_rotation(270)
        assert page.rotation == 270


def test_image_is_placed_in_the_rectangle(tmp_path):
    from PIL import Image
    buffer = io.BytesIO()
    Image.new("RGBA", (40, 20), (255, 0, 0, 255)).save(buffer, "PNG")
    with sailing_pdf.open(single_column(tmp_path / "a.pdf")) as doc:
        doc[0].insert_image((100, 100, 300, 200), stream=buffer.getvalue())
        with doc[0].get_pixmap(dpi=72) as pix:
            image = pix.to_pil().convert("RGB")
    assert image.getpixel((200, 150)) == (255, 0, 0)
    assert image.getpixel((90, 150)) != (255, 0, 0)
