# SPDX-License-Identifier: Apache-2.0
"""Paper ColumnFix acceptance cases, ported from the original PDFium branch."""
from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from pypdf import PdfReader, PdfWriter
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen import canvas

import sailing_pdf
from sailing_pdf import analyze_page, analyze_pdf
from builders import HEIGHT, WIDTH, article_ids, korean_font, paper, single_column


def test_two_column_spatial_order(pdf):
    paper(pdf)
    result = analyze_pdf(pdf)[0]
    assert result.kind == "two_column"
    assert result.confidence >= 0.48
    assert article_ids(result.markdown) == list(range(1, 21))
    assert result.markdown.startswith("Study of Independent")
    assert all(block.bbox.width > 0 and block.bbox.height > 0 for block in result.paragraphs)


def test_form_page_does_not_change_previous_page(pdf, tmp_path):
    paper(pdf)
    mixed = paper(tmp_path / "mixed.pdf", form=True)
    assert analyze_pdf(pdf)[0].markdown == analyze_pdf(mixed)[0].markdown


def _scaled_columns(path: Path, starts, width_for_row, text):
    document = canvas.Canvas(str(path), pagesize=(612, 792))
    for column, x in enumerate(starts):
        for row in range(18):
            line_text = text.format(column * 18 + row + 1)
            line = document.beginText(x, 740 - row * 16)
            line.setFont("Times-Roman", 10)
            scale = width_for_row(row) / pdfmetrics.stringWidth(line_text, "Times-Roman", 10)
            line.setHorizScale(scale * 100)
            line.textLine(line_text)
            document.drawText(line)
    document.save()


def test_justified_lines_do_not_merge_across_established_gutter(pdf):
    _scaled_columns(pdf, (50, 310), lambda row: 240 if 8 <= row < 12 else 220,
                    "Article {:03d}. Each column keeps independent reading order.")
    page = sailing_pdf.extract(pdf).pages[0]
    assert page.diagnostics.kind == "two_column"
    assert article_ids(page.text) == list(range(1, 37))


def test_narrow_gutter_with_no_previously_separated_rows(pdf):
    _scaled_columns(pdf, (54, 315), lambda row: 243,
                    "Article {:03d}. Keep all lines within their own column.")
    page = sailing_pdf.extract(pdf).pages[0]
    assert page.diagnostics.kind == "two_column"
    assert article_ids(page.text) == list(range(1, 37))


def test_two_pages_keep_page_order(pdf):
    paper(pdf, pages=2)
    pages = analyze_pdf(pdf)
    assert article_ids(pages[0].markdown) == list(range(1, 21))
    assert article_ids(pages[1].markdown) == list(range(21, 41))


def test_single_column_abstains(pdf):
    single_column(pdf)
    result = analyze_pdf(pdf)[0]
    assert result.kind == "single_column"
    assert result.split_x is None


def test_full_width_mid_page_separator(pdf):
    paper(pdf, separator=True)
    markdown = analyze_pdf(pdf)[0].markdown
    assert article_ids(markdown) == list(range(1, 41))
    assert markdown.index("Article 020.") < markdown.index("FULL WIDTH") < markdown.index("Article 021.")


@pytest.mark.parametrize("rotation", [90, 180, 270])
def test_native_page_rotations_recover_reading_order(pdf, tmp_path, rotation):
    single_column(pdf)
    writer = PdfWriter()
    writer.add_page(PdfReader(pdf).pages[0].rotate(rotation))
    rotated = tmp_path / f"rotated-{rotation}.pdf"
    with rotated.open("wb") as stream:
        writer.write(stream)
    result = analyze_pdf(rotated)[0]
    assert result.kind == "rotated_text"
    assert "text_orientation_corrected" in result.warnings
    assert "Paragraph line 00" in result.markdown


def test_three_prose_columns_read_column_by_column(pdf):
    document = canvas.Canvas(str(pdf), pagesize=A4)
    document.setFont("Helvetica-Bold", 12)
    document.drawCentredString(WIDTH / 2, HEIGHT - 50, "A heading across all three columns")
    document.setFont("Helvetica", 8)
    for column, x in enumerate((40, 225, 410)):
        for row in range(10):
            document.drawString(x, HEIGHT - 80 - row * 12,
                                f"Article {column * 10 + row + 1:03d}. Prose keeps its column order.")
    document.save()
    result = analyze_pdf(pdf)[0]
    assert result.kind == "multi_column"
    assert result.markdown.startswith("A heading across all three columns")
    assert article_ids(result.markdown) == list(range(1, 31))


def test_three_columns_of_short_cells_stay_in_row_order(pdf):
    document = canvas.Canvas(str(pdf), pagesize=A4)
    document.setFont("Helvetica", 8)
    for x in (40, 225, 410):
        for row in range(10):
            document.drawString(x, HEIGHT - 80 - row * 16, f"Section {row:02d} long-cell value")
    document.save()
    result = analyze_pdf(pdf)[0]
    assert result.kind == "unsupported_layout"
    assert "more_than_two_columns" in result.warnings


def test_korean_text_preservation(pdf):
    from reportlab.pdfbase.ttfonts import TTFont
    font = korean_font()
    if font is None:
        pytest.skip("Set SAILING_PDF_TEST_FONT to a Korean TrueType font")
    pdfmetrics.registerFont(TTFont("SailingKoreanTest", str(font)))
    document = canvas.Canvas(str(pdf), pagesize=A4)
    document.setFont("SailingKoreanTest", 9)
    for row in range(10):
        document.drawString(45, HEIGHT - 65 - row * 17,
                            f"왼쪽 문단 {row + 1:02d} 논문 첫 번째 열을 정확하게 읽어야 합니다.")
        document.drawString(325, HEIGHT - 65 - row * 17,
                            f"오른쪽 문단 {row + 1:02d} 논문 두 번째 열을 정확하게 읽어야 합니다.")
    document.save()
    result = analyze_pdf(pdf)[0]
    assert result.kind == "two_column"
    assert "왼쪽 문단 01" in result.markdown
    assert result.markdown.index("왼쪽 문단 10") < result.markdown.index("오른쪽 문단 01")


def test_crop_box_origin(pdf, tmp_path):
    single_column(pdf)
    original = analyze_pdf(pdf)[0]
    writer = PdfWriter()
    page = PdfReader(pdf).pages[0]
    page.cropbox.lower_left = (20, 20)
    page.cropbox.upper_right = (WIDTH - 20, HEIGHT - 20)
    writer.add_page(page)
    cropped = tmp_path / "cropped.pdf"
    with cropped.open("wb") as stream:
        writer.write(stream)
    result = analyze_pdf(cropped)[0]
    assert original.lines[0].bbox.x0 - 20 == pytest.approx(result.lines[0].bbox.x0, abs=0.01)
    assert original.lines[0].bbox.y0 - 20 == pytest.approx(result.lines[0].bbox.y0, abs=0.01)


def test_supplementary_unicode_pair_is_preserved():
    textpage = SimpleNamespace(raw=object(), count_chars=lambda: 2, close=lambda: None)
    page = SimpleNamespace(get_textpage=lambda: textpage, get_size=lambda: (100, 100),
                           get_bbox=lambda: (0, 0, 100, 100), get_rotation=lambda: 0)

    def loose_box(_handle, _index, rect):
        rect.left, rect.bottom, rect.right, rect.top = 10, 80, 20, 90
        return True

    with patch("sailing_pdf.paper_columnfix.pdfium_raw.FPDFText_GetUnicode",
               side_effect=[0xD842, 0xDFB7]),             patch("sailing_pdf.paper_columnfix.pdfium_raw.FPDFText_GetLooseCharBox", loose_box),             patch("sailing_pdf.paper_columnfix.pdfium_raw.FPDFText_GetCharAngle", return_value=0.0), \
            patch("sailing_pdf.paper_columnfix.pdfium_raw.FPDFText_GetText", return_value=0):
        assert analyze_page(page, 1).markdown == "𠮷"


def test_no_pymupdf_imports():
    package = Path(sailing_pdf.__file__).resolve().parent
    forbidden = re.compile(r"(?:from|import)\s+(?:fitz|pymupdf|pymupdf4llm)\b")
    for path in package.glob("*.py"):
        assert forbidden.search(path.read_text(encoding="utf-8")) is None, path.name


def test_changing_magazine_columns_with_shuffled_content(pdf):
    import random
    document = canvas.Canvas(str(pdf), pagesize=(612, 792))
    operations = []
    token = 1
    for top, starts, rows, width in ((740, (40, 320), 8, 240),
                                    (480, (40, 230, 420), 8, 150)):
        for x in starts:
            for row in range(rows):
                operations.append((x, top - row * 16, width,
                                   f"Article {token:03d}. Every section keeps its own column reading order."))
                token += 1
    random.Random(7).shuffle(operations)
    for x, y, width, text in operations:
        line = document.beginText(x, y)
        line.setFont("Helvetica", 9)
        line.setHorizScale(100 * width / pdfmetrics.stringWidth(text, "Helvetica", 9))
        line.textLine(text)
        document.drawText(line)
    document.save()
    result = sailing_pdf.extract(pdf, tables=False).pages[0]
    assert result.diagnostics.kind == "regional"
    assert article_ids(result.text) == list(range(1, token))


def test_duplicate_overprint_is_removed_without_losing_other_text(pdf):
    document = canvas.Canvas(str(pdf))
    document.setFont("Helvetica", 12)
    for offset in (0, 0.15):
        document.drawString(50 + offset, 700, "Repeated overprint stays readable.")
    document.drawString(50, 670, "Separate text survives.")
    document.save()
    page = sailing_pdf.extract(pdf, tables=False).pages[0]
    assert page.text.count("Repeated overprint stays readable.") == 1
    assert "Separate text survives." in page.text
    # Some PDFium builds already remove these overprints before returning glyphs.


def test_nonconsecutive_duplicate_glyphs_are_removed():
    from sailing_pdf._reading_order import clean_glyphs
    from sailing_pdf.paper_columnfix import Glyph
    glyphs = [Glyph(0, "A", 10, 10, 20, 20), Glyph(1, "B", 30, 10, 40, 20),
              Glyph(2, "A", 10.15, 10, 20.15, 20)]
    kept, duplicates, overlap = clean_glyphs(glyphs)
    assert [g.char for g in kept] == ["A", "B"]
    assert duplicates == 1 and not overlap


def test_different_overlapping_letters_warn_instead_of_disappearing(pdf):
    document = canvas.Canvas(str(pdf))
    document.setFont("Courier", 12)
    document.drawString(50, 700, "AAAA")
    document.drawString(50, 700, "BBBB")
    document.save()
    page = sailing_pdf.extract(pdf, tables=False).pages[0]
    assert page.text.count("A") == 4 and page.text.count("B") == 4
    assert "overlapping_text" in page.diagnostics.warnings
    assert page.diagnostics.confidence <= 0.25
