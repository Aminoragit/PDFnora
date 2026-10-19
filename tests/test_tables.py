# SPDX-License-Identifier: Apache-2.0
"""Table results depend only on the page: not on read order, other pages, workers or limits."""
from __future__ import annotations

import pytest
from reportlab.pdfgen import canvas

import sailing_pdf
from sailing_pdf import tables
from sailing_pdf.paper_columnfix import visible_matrix

LETTERS = (("A", 20, 150), ("B", 80, 150), ("C", 170, 150), ("D", 20, 50), ("E", 80, 50), ("F", 170, 50))
DIVIDED_AT_100 = [["A", "B C"], ["D", "E F"]]
DIVIDED_AT_200 = [["A B", "C"], ["D E", "F"]]


def framed_grid(document: canvas.Canvas, x: float, y: float, divider: float) -> None:
    """One path: frame, a vertical rule at ``divider`` and a middle rule.

    Grids with different dividers have the same size, segment count and end points.
    """
    shape = document.beginPath()
    shape.moveTo(x, y)
    shape.lineTo(x + 200, y)
    shape.lineTo(x + 200, y + 200)
    shape.lineTo(x, y + 200)
    shape.close()
    shape.moveTo(x + divider, y)
    shape.lineTo(x + divider, y + 200)
    shape.moveTo(x, y + 100)
    shape.lineTo(x + 200, y + 100)
    document.drawPath(shape, stroke=1, fill=0)
    for text, dx, dy in LETTERS:
        document.drawString(x + dx, y + dy, text)


def two_pages(path):
    document = canvas.Canvas(str(path), pagesize=(300, 300), pageCompression=0)
    for divider in (50, 150):
        framed_grid(document, 50, 50, divider)
        document.showPage()
    document.save()
    return path


def rows(page) -> list:
    return [[list(row) for row in table.rows] for table in page.find_tables()]


def test_tables_do_not_depend_on_page_order(pdf):
    two_pages(pdf)
    with sailing_pdf.open(pdf) as document:
        first, second = rows(document[0]), rows(document[1])
    with sailing_pdf.open(pdf) as document:
        second_first, first_second = rows(document[1]), rows(document[0])
        again = [rows(document[1]), rows(document[0]), rows(document[1])]
    assert first == [DIVIDED_AT_100] and second == [DIVIDED_AT_200]
    assert (second_first, first_second) == (second, first)
    assert again == [second, first, second]
    with sailing_pdf.open(pdf) as document:
        assert [list(r) for r in document[1].extract().blocks[0].rows] == DIVIDED_AT_200


def test_paths_that_differ_inside_are_told_apart_on_one_page(pdf):
    document = canvas.Canvas(str(pdf), pagesize=(600, 300), pageCompression=0)
    framed_grid(document, 50, 50, 50)
    framed_grid(document, 330, 50, 150)
    document.save()
    with sailing_pdf.open(pdf) as opened:
        assert rows(opened[0]) == [DIVIDED_AT_100, DIVIDED_AT_200]


def test_tables_are_the_same_for_any_worker_count(pdf):
    document = canvas.Canvas(str(pdf), pagesize=(300, 300), pageCompression=0)
    for page in range(34):  # enough pages for two table workers
        framed_grid(document, 50, 50, 50 if page % 3 else 150)
        document.showPage()
    document.save()
    single = sailing_pdf.extract(pdf, workers=1)
    assert sailing_pdf.extract(pdf, workers=2).to_dict() == single.to_dict()
    with sailing_pdf.open(pdf) as opened:
        backwards = [opened[index].extract() for index in reversed(range(len(opened)))]
    assert [page.to_dict() for page in reversed(backwards)] == [p.to_dict() for p in single.pages]
    assert [[list(r) for r in page.blocks[0].rows] for page in single.pages[:3]] == \
        [DIVIDED_AT_200, DIVIDED_AT_100, DIVIDED_AT_100]


def awkward_paths(path):
    """Closed shapes, curves, nested Form XObjects and a rotated page."""
    document = canvas.Canvas(str(path), pagesize=(400, 400), pageCompression=0)
    document.rect(40, 40, 120, 80)
    document.roundRect(200, 40, 120, 80, 12)
    document.bezier(40, 300, 80, 360, 120, 240, 160, 300)
    shape = document.beginPath()
    shape.moveTo(200, 200)
    shape.lineTo(320, 200)
    shape.curveTo(330, 220, 330, 240, 320, 260)
    shape.lineTo(200, 260)
    shape.close()
    document.drawPath(shape, stroke=1, fill=1)
    document.beginForm("inner")
    document.line(10, 10, 90, 10)
    document.line(10, 10, 10, 60)
    document.endForm()
    document.beginForm("outer")
    document.saveState()
    document.translate(20, 30)
    document.scale(1.5, 0.5)
    document.doForm("inner")
    document.restoreState()
    document.endForm()
    document.saveState()
    document.translate(60, 140)
    document.rotate(90)
    document.doForm("outer")
    document.restoreState()
    document.doForm("outer")
    document.showPage()
    document.setPageRotation(90)
    framed_grid(document, 50, 50, 150)
    document.rect(20, 20, 360, 360)
    document.showPage()
    document.save()
    return path


@pytest.mark.skipif(tables._native is None, reason="native core not built")
def test_native_rules_match_the_python_reader(pdf):
    for path in (two_pages(pdf), awkward_paths(pdf.with_name("awkward.pdf"))):
        with sailing_pdf.open(path) as document:
            for index in range(len(document)):
                page = document._load(index)
                try:
                    native = tables.ruling_edges(page)
                    assert native == tables._python_ruling_edges(page, visible_matrix(page))
                    assert native[0] and native[1]
                finally:
                    page.close()


def grid_page(path, lines: int):
    document = canvas.Canvas(str(path), pagesize=(lines * 6 + 100, lines * 6 + 100))
    for k in range(lines + 1):
        document.line(50 + k * 6, 50, 50 + k * 6, 50 + lines * 6)
        document.line(50, 50 + k * 6, 50 + lines * 6, 50 + k * 6)
    for text, x, y in (("w", 51, 51), ("x", 57, 51), ("y", 51, 57), ("z", 57, 57)):
        document.drawString(x, y, text)
    document.drawString(50, lines * 6 + 60, "A caption above the grid")
    document.save()
    return path


@pytest.mark.parametrize("limit, value", [("MAX_PAGE_SEGMENTS", 50), ("MAX_RULE_CROSSINGS", 200),
                                          ("MAX_TABLE_STEPS", 300)])
def test_work_limits_end_table_detection_and_keep_the_text(pdf, monkeypatch, limit, value):
    grid_page(pdf, 30)
    with sailing_pdf.open(pdf) as document:
        result = document[0].extract()
    assert [b.type for b in result.blocks] == ["text", "table"] and result.diagnostics.warnings == ()
    monkeypatch.setattr(tables, limit, value)
    with sailing_pdf.open(pdf) as document:
        limited = document[0].extract()
        assert document[0].find_tables() == ()
    assert limited.diagnostics.warnings == ("vector_graphics_too_complex_for_tables",)
    assert {b.type for b in limited.blocks} == {"text"}
    # The cell text is still there, once, as running text.
    assert [limited.text.count(letter) for letter in "wxyz"] == [1, 1, 1, 1]
    assert "A caption above the grid" in limited.text


def test_glyph_assignment_is_limited_across_the_page_tables(pdf, monkeypatch):
    from sailing_pdf import extraction
    document = canvas.Canvas(str(pdf), pagesize=(600, 300), pageCompression=0)
    framed_grid(document, 50, 50, 50)
    framed_grid(document, 330, 50, 150)
    document.save()
    budgets, real = [], extraction.cell_rows

    def recording(cells, glyphs, raw, taken, budget):
        budgets.append(budget)
        return real(cells, glyphs, raw, taken, budget)

    monkeypatch.setattr(extraction, "cell_rows", recording)
    with sailing_pdf.open(pdf) as opened:
        assert len(opened[0].find_tables()) == 2
    assert len(budgets) == 2 and budgets[0] is budgets[1]  # one budget for the page
    needed = tables.MAX_TABLE_STEPS - budgets[0][0]  # both tables' glyph assignment

    def short(cells, glyphs, raw, taken, budget):
        budget[0] = min(budget[0], needed - 1)  # enough for the first table only
        return real(cells, glyphs, raw, taken, budget)

    monkeypatch.setattr(extraction, "cell_rows", short)
    with sailing_pdf.open(pdf) as opened:
        page = opened[0].extract()
    assert page.diagnostics.warnings == ("vector_graphics_too_complex_for_tables",)
    assert {b.type for b in page.blocks} == {"text"}  # all or nothing: no table is kept
    assert [page.text.count(letter) for letter in "ABCDEF"] == [2] * 6
    with pytest.raises(tables.TooComplex):
        real([(0.0, 0.0, 300.0, 300.0)], [], [], budget=[-1])
