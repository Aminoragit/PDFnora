# SPDX-License-Identifier: Apache-2.0
"""Real OCR plus rule geometry: tables are atomic, original words occur once."""
from __future__ import annotations

import pytest
from PIL import Image, ImageDraw
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

import sailing_pdf
from sailing_pdf import Box, Settings, TextLine, Word
from sailing_pdf import _ocr_tables
from test_ocr import executable, scan_font


@pytest.mark.parametrize("vector", [False, True])
def test_raster_grid_uses_ocr_cells_and_never_the_hidden_native_answers(pdf, vector):
    command = executable()
    if not command:
        pytest.skip("Tesseract not installed")
    with Image.new("L", (1600, 1800), 255) as image:
        draw = ImageDraw.Draw(image)
        xs, ys = (100, 800, 1450), (200, 320, 440, 560)
        for x in xs:
            draw.line((x, ys[0], x, ys[-1]), fill=0, width=3)
        for y in ys:
            draw.line((xs[0], y, xs[-1], y), fill=0, width=3)
        for row, values in enumerate((("NAME", "QTY"), ("ALPHA", "5"), ("BETA", "7"))):
            for x, text in zip((130, 830), values):
                draw.text((x, 230 + row * 120), text, font=scan_font(44), fill=0)
        doc = canvas.Canvas(str(pdf), pagesize=(600, 675))
        doc.drawImage(ImageReader(image), 0, 0, width=600, height=675)
        if vector:
            for x in xs:
                doc.line(x * .375, 675 - ys[0] * .375, x * .375, 675 - ys[-1] * .375)
            for y in ys:
                doc.line(xs[0] * .375, 675 - y * .375, xs[-1] * .375, 675 - y * .375)
            hidden = doc.beginText()
            hidden.setTextRenderMode(3)
            hidden.setFont("Helvetica", 9)
            for row in range(3):
                for x in (130, 830):
                    hidden.setTextOrigin(x * .375, 675 - (265 + row * 120) * .375)
                    hidden.textOut("NATIVE_SENTINEL")
            doc.drawText(hidden)
        doc.save()
    settings = Settings(ocr="force", tesseract_command=command)
    with sailing_pdf.open(pdf, settings=settings) as document:
        page = document[0]
        found = page.find_tables(strict=True)
        result = page.extract()
        blocks = [b for b in result.blocks if b.type == "table"]
        assert len(found) == len(blocks) == 1
        assert found[0].rows == blocks[0].rows == (("NAME", "QTY"), ("ALPHA", "5"), ("BETA", "7"))
        assert blocks[0].source == "ocr"
        assert "NATIVE_SENTINEL" not in result.text
        assert result.text.count("ALPHA") == result.text.count("BETA") == 1
        words = page.get_text("words")
        assert [w[4] for w in words] == ["NAME", "QTY", "ALPHA", "5", "BETA", "7"]
        assert page.extract(dpi=144).text == result.text
        assert page.find_tables()[0].rows == found[0].rows


def test_word_centers_in_cells_precede_following_heading_and_outside_words_survive(monkeypatch):
    cells = [(x0, y0, x1, y1) for y0, y1 in ((50, 70), (70, 90), (90, 110))
             for x0, x1 in ((40, 100), (100, 160))]
    words = [Word(text, Box(x + 3, y + 3, x + 28, y + 15)) for text, x, y in
             (("A", 40, 50), ("B", 100, 50), ("C", 40, 70), ("D", 100, 70),
              ("E", 40, 90), ("F", 100, 90), ("After", 40, 130))]
    lines = []
    for word in words:
        line = TextLine(word.text, word.bbox)
        line.__dict__["words"] = (word,)
        lines.append(line)
    memo = {"ocr_table_groups": [cells]}
    found, remaining, warnings = _ocr_tables.extract_tables(None, lines, memo, [], force=True)
    assert found[0].rows == (("A", "B"), ("C", "D"), ("E", "F"))
    assert [line.text for line in remaining] == ["After"]
    assert warnings == ("ocr_tables_reconstructed",)


def test_merged_ocr_cells_render_as_html_spans():
    # A header over two columns and a group label over two rows, as in a scanned grade table.
    cells = [(40, 50, 160, 70), (160, 50, 220, 70),
             (40, 70, 100, 110), (100, 70, 160, 90), (160, 70, 220, 90),
             (100, 90, 160, 110), (160, 90, 220, 110)]
    placed = (("Kind", 40, 50), ("Value", 160, 50), ("Low", 40, 70), ("A", 100, 70),
              ("1", 160, 70), ("B", 100, 90), ("2", 160, 90))
    lines = []
    for text, x, y in placed:
        word = Word(text, Box(x + 3, y + 3, x + 28, y + 15))
        line = TextLine(text, word.bbox)
        line.__dict__["words"] = (word,)
        lines.append(line)
    found, _remaining, _warnings = _ocr_tables.extract_tables(
        None, lines, {"ocr_table_groups": [cells]}, [], force=True)
    assert found[0].rows == (("Kind", "", "Value"), ("Low", "A", "1"), ("", "B", "2"))
    assert '<td colspan="2">Kind</td>' in found[0].markdown
    assert '<td rowspan="2">Low</td>' in found[0].markdown


def test_ocr_cell_budget_does_not_remove_text(monkeypatch):
    word = Word("unchanged", Box(10, 10, 80, 20))
    line = TextLine(word.text, word.bbox)
    line.__dict__["words"] = (word,)
    monkeypatch.setattr(_ocr_tables.tables, "MAX_TABLE_STEPS", 0)
    memo = {"ocr_table_groups": [[(0, 0, 50, 30), (50, 0, 100, 30),
                                  (0, 30, 50, 60), (50, 30, 100, 60)]]}
    found, remaining, warnings = _ocr_tables.extract_tables(None, [line], memo, [], force=True)
    assert not found and remaining == [line] and warnings == ("ocr_tables_too_complex",)


def test_dotted_body_divider_does_not_split_merged_header():
    # Solid outer/header grid, dotted partial row rules and an inner divider
    # whose raster projection overlaps the header text's horizontal position.
    cells = [(0, 0, 120, 15), (120, 0, 240, 15),
             (0, 15, 120, 60), (120, 15, 240, 60)]
    horizontal = [(y, 70, 240) for y in (25, 30, 45)]
    refined = _ocr_tables._faint_cells(cells, (horizontal, [(70, 0, 60)]))
    assert (0, 0, 120, 15) in refined
    assert (0, 15, 70, 60) in refined
    assert (70, 15, 120, 25) in refined
    assert (70, 30, 120, 45) in refined


def test_letter_stems_near_long_dotted_rule_do_not_hide_it():
    with Image.new('L', (800, 600), 255) as image:
        draw = ImageDraw.Draw(image)
        for y in (80, 200, 320, 440):
            draw.line((50, y, 750, y), fill=0)
        for y in range(80, 441, 3):
            draw.line((400, y, 400, min(440, y + 1)), fill=0)
        # Neighboring glyph stems are much shorter than the actual rule.
        for x in range(392, 409, 2):
            draw.line((x, 110, x, 118), fill=0)
        _h, vertical = _ocr_tables.raster_rules(image, (800, 600), faint=True)
    assert any(abs(x - 400) <= 1 and bottom - top > 300 for x, top, bottom in vertical)
