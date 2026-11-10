# SPDX-License-Identifier: Apache-2.0
"""Table results depend only on the page: not on read order, other pages, workers or limits.

Also: merged cells, ruled and borderless tables on one page, and what find_tables reports.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

import sailing_pdf
from sailing_pdf import Box, TableCell, tables
from sailing_pdf.paper_columnfix import visible_matrix

LETTERS = (("A", 20, 150), ("B", 80, 150), ("C", 170, 150), ("D", 20, 50), ("E", 80, 50), ("F", 170, 50))
DIVIDED_AT_100 = [["A", "B C"], ["D", "E F"]]
DIVIDED_AT_200 = [["A B", "C"], ["D E", "F"]]


def test_open_sides_below_shaded_header_preserve_outer_column_cells(pdf):
    doc = canvas.Canvas(str(pdf), pagesize=(400, 250))
    for y in (80, 110, 140, 170):
        doc.line(30, y, 370, y)
    for x in (30, 370):
        doc.line(x, 140, x, 170)  # Outer rules intentionally stop below header.
    doc.line(200, 80, 200, 170)
    for y, values in ((150, ("Region", "Change")), (120, ("North", "+2.0")),
                      (90, ("South", "-1.0"))):
        for x, value in zip((40, 210), values):
            doc.drawString(x, y, value)
    doc.save()
    with sailing_pdf.open(pdf) as document:
        table = document[0].find_tables()[0]
        assert table.rows == (("Region", "Change"), ("North", "+2.0"), ("South", "-1.0"))
        assert document[0].extract().text.count("North") == 1


def test_open_edge_inference_requires_an_existing_anchor_and_local_rows():
    horizontal = [(y, 20, 200) for y in (20, 40, 60)]
    assert not tables.find_cell_groups(horizontal, [(110, 20, 60)])
    distant = [(y, 20, 200) for y in (20, 40, 300)]
    groups = tables.find_cell_groups(distant, [(20, 20, 40), (110, 20, 300), (200, 20, 40)])
    assert all(cell[3] <= 40 for group in groups for cell in group)


def test_open_edges_do_not_absorb_a_nearby_full_width_notice_box():
    horizontal = [(y, 20, 200) for y in (20, 40, 60, 80, 85, 105)]
    vertical = [(20, 20, 40), (200, 20, 40), (110, 20, 80),
                (20, 85, 105), (200, 85, 105)]
    groups = tables.find_cell_groups(horizontal, vertical)
    assert len(groups) == 1
    assert tables.cells_bbox(groups[0]) == (20, 20, 200, 80)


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

    def recording(cells, glyphs, raw, taken, budget, owners=None):
        budgets.append(budget)
        return real(cells, glyphs, raw, taken, budget, owners=owners)

    monkeypatch.setattr(extraction, "cell_rows", recording)
    with sailing_pdf.open(pdf) as opened:
        assert len(opened[0].find_tables()) == 2
    assert len(budgets) == 2 and budgets[0] is budgets[1]  # one budget for the page
    needed = tables.MAX_TABLE_STEPS - budgets[0][0]  # both tables' glyph assignment

    def short(cells, glyphs, raw, taken, budget, owners=None):
        budget[0] = min(budget[0], needed - 1)  # enough for the first table only
        return real(cells, glyphs, raw, taken, budget, owners=owners)

    monkeypatch.setattr(extraction, "cell_rows", short)
    with sailing_pdf.open(pdf) as opened:
        page = opened[0].extract()
    assert page.diagnostics.warnings == ("vector_graphics_too_complex_for_tables",)
    assert {b.type for b in page.blocks} == {"text"}  # all or nothing: no table is kept
    assert [page.text.count(letter) for letter in "ABCDEF"] == [2] * 6
    with pytest.raises(tables.TooComplex):
        real([(0.0, 0.0, 300.0, 300.0)], [], [], budget=[-1])


def merged_table(path):
    """Name | Scores over two columns; Kim over two rows; one empty cell."""
    document = canvas.Canvas(str(path), pagesize=(400, 300), pageCompression=0)
    for y in (250, 220, 160):
        document.line(50, y, 350, y)
    document.line(150, 190, 350, 190)  # stops at "Kim": a row span
    for x in (50, 150, 350):
        document.line(x, 160, x, 250)
    document.line(250, 160, 250, 220)  # stops below "Scores": a column span
    for text, x, y in (("Name", 60, 230), ("Scores", 160, 230), ("Kim", 60, 185),
                       ("90", 160, 200), ("85", 160, 170), ("77", 260, 170)):
        document.drawString(x, y, text)
    document.save()
    return path


def test_merged_cells_keep_their_spans(pdf, tmp_path):
    merged_table(pdf)
    with sailing_pdf.open(pdf) as document:
        table, = document[0].find_tables()
    assert table.rows == (("Name", "Scores", ""), ("Kim", "90", ""), ("", "85", "77"))
    assert [(c.row, c.column, c.row_span, c.column_span, c.text) for c in table.cells] == [
        (0, 0, 1, 1, "Name"), (0, 1, 1, 2, "Scores"), (1, 0, 2, 1, "Kim"),
        (1, 1, 1, 1, "90"), (1, 2, 1, 1, ""), (2, 1, 1, 1, "85"), (2, 2, 1, 1, "77")]
    # "Kim" covers row 2 of column 0; the cell right of "90" is empty: rows cannot tell, cells can.
    assert table.cells[2].bbox.y1 == table.bbox.y1 and table.cells[4].bbox.x1 == table.bbox.x1
    result = sailing_pdf.extract(pdf, tmp_path / "out", render_pages=False)
    block, = (b for b in result.pages[0].blocks if b.type == "table")
    assert block.cells == table.cells
    exported = json.loads((tmp_path / "out" / "document.json").read_text("utf-8"))
    cells = next(b for b in exported["pages"][0]["blocks"] if b["type"] == "table")["cells"]
    assert [TableCell(**{**c, "bbox": Box(**c["bbox"])}) for c in cells] == list(table.cells)
    assert sailing_pdf.extract(pdf, workers=1).to_dict() == result.to_dict()


def ruled_then_aligned(path, boxed: bool = False, sparse: bool = False):
    """A ruled table at the top, then short labels in four rows of three columns: a
    borderless table, or the labels of a drawn diagram (``boxed``), or labels staggered
    over nine columns that line up but leave most of their grid empty (``sparse``)."""
    document = canvas.Canvas(str(path), pagesize=A4, pageCompression=0)
    document.setFont("Helvetica", 10)
    top = A4[1] - 60
    for x in (50, 200, 350, 500):
        document.line(x, top - 90, x, top)
    for k in range(4):
        document.line(50, top - 30 * k, 500, top - 30 * k)
    for row in range(3):
        for column in range(3):
            document.drawString(60 + column * 150, top - 20 - row * 30, f"R{row}{column}")
    for row in range(9 if sparse else 4):
        y = top - 260 - row * 30
        shift = 50 * (row % 3) if sparse else 0
        for column, x in enumerate((60, 240, 420)):
            document.drawString(x + shift, y, f"B{row}{column}")
            if boxed:
                document.rect(x - 8, y - 8, 80, 22)
    document.save()
    return path


def test_ruled_and_borderless_tables_on_one_page(pdf):
    ruled_then_aligned(pdf)
    with sailing_pdf.open(pdf) as document:
        found = document[0].find_tables()
        page = document[0].extract()
    assert [table.rows for table in found] == [
        tuple((f"R{r}0", f"R{r}1", f"R{r}2") for r in range(3)),
        tuple((f"B{r}0", f"B{r}1", f"B{r}2") for r in range(4))]  # no empty rows between
    assert found.warnings == ()
    assert [b.type for b in page.blocks] == ["table", "table"]
    words = [w for t in found for row in t.rows for w in row if w]
    assert sorted(words) == sorted(f"{p}{r}{c}" for p, n in (("R", 3), ("B", 4))
                                   for r in range(n) for c in range(3))


@pytest.mark.parametrize("kind", ["boxed", "sparse"])
def test_drawings_and_loose_words_beside_a_ruled_table_stay_text(pdf, kind):
    ruled_then_aligned(pdf, **{kind: True})
    with sailing_pdf.open(pdf) as document:
        found = document[0].find_tables()
        text = document[0].get_text()
    assert [table.rows[0] for table in found] == [("R00", "R01", "R02")]
    assert all(text.count(f"B{r}{c}") == 1 for r in range(4) for c in range(3))
    assert found.warnings == ()


def test_find_tables_tells_no_tables_from_tables_not_extracted(pdf, monkeypatch):
    document = canvas.Canvas(str(pdf), pagesize=(300, 300), pageCompression=0)
    document.drawString(50, 260, "No table on this page")
    document.showPage()
    document.setPageRotation(90)  # the grid's words run down the screen
    shape = document.beginPath()
    shape.rect(50, 50, 200, 200)
    shape.moveTo(150, 50)
    shape.lineTo(150, 250)
    shape.moveTo(50, 150)
    shape.lineTo(250, 150)
    document.drawPath(shape)
    for text, x, y in (("North", 60, 200), ("East", 160, 200), ("South", 60, 100), ("West", 160, 100)):
        document.drawString(x, y, text)
    document.showPage()
    document.setPageRotation(90)
    document.translate(150, 150)
    document.rotate(15)  # Text baselines are not a supported uniform quarter turn.
    document.translate(-150, -150)
    document.drawPath(shape)
    for text, x, y in (("North", 60, 200), ("East", 160, 200), ("South", 60, 100), ("West", 160, 100)):
        document.drawString(x, y, text)
    document.save()
    with sailing_pdf.open(pdf) as document:
        assert document[0].find_tables(strict=True) == ()
        rotated = document[1].find_tables()
        assert rotated[0].rows == (("North", "East"), ("South", "West"))
        assert not rotated.warnings and document[1].find_tables(strict=True) == rotated
        unsupported = document[2].find_tables()
        assert unsupported == () and unsupported.warnings == ("rotated_tables_not_extracted",)
        with pytest.raises(ValueError, match="rotated_tables_not_extracted"):
            document[2].find_tables(strict=True)
    grid_page(pdf.with_name("grid.pdf"), 30)
    monkeypatch.setattr(tables, "MAX_RULE_CROSSINGS", 200)
    with sailing_pdf.open(pdf.with_name("grid.pdf")) as document:
        limited = document[0].find_tables()
        assert limited.warnings == ("vector_graphics_too_complex_for_tables",)
        assert "warnings=('vector_graphics_too_complex_for_tables',)" in repr(limited)


def test_page_calls_share_work_in_any_order(pdf, monkeypatch):
    from sailing_pdf import extraction
    ruled_then_aligned(pdf)
    calls = {"glyphs": 0, "rules": 0}
    characters, rules = extraction._characters, extraction.ruling_edges

    def counting_characters(*args):
        calls["glyphs"] += 1
        return characters(*args)

    def counting_rules(*args):
        calls["rules"] += 1
        return rules(*args)

    with sailing_pdf.open(pdf) as document:
        fresh = {option: document[0].get_text(option)
                 for option in ("words", "text", "markdown", "blocks", "dict")}
        fresh_tables = document[0].find_tables()
        monkeypatch.setattr(extraction, "_characters", counting_characters)
        monkeypatch.setattr(extraction, "ruling_edges", counting_rules)
        for order in (("words", "text", "tables", "markdown", "blocks", "dict"),
                      ("tables", "dict", "blocks", "markdown", "text", "words")):
            page = document[0]
            calls.update(glyphs=0, rules=0)
            for option in order:
                if option == "tables":
                    assert page.find_tables() == fresh_tables
                else:
                    assert page.get_text(option) == fresh[option]
            assert calls == {"glyphs": 1, "rules": 1}
            assert page.rect == document[0].rect and page.rotation == 0
    with pytest.raises(ValueError, match="document_closed"):
        page.get_text()


def test_table_scores_react_to_each_kind_of_error():
    import importlib.util
    # Next to the tests, not the package: a wheel under test lives in site-packages.
    path = Path(__file__).resolve().parents[1] / "benchmarks" / "tables.py"
    if not path.exists():
        pytest.skip("benchmarks/ is not next to the tests")
    spec = importlib.util.spec_from_file_location("table_bench", path)
    bench = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bench)

    def cell(row, column, text, row_span=1, column_span=1):
        return {"row": row, "column": column, "row_span": row_span, "column_span": column_span,
                "text": text}

    truth = [{"bbox": [0, 0, 300, 60], "cells": [
        cell(0, 0, "Name"), cell(0, 1, "Scores", column_span=2),
        cell(1, 0, "Kim"), cell(1, 1, "90"), cell(1, 2, "85")]}]

    def scores(found):
        return bench.summary(bench.score_page(truth, found))

    assert scores(truth) == {"tables": 1, "found": 1, "precision": 1.0, "recall": 1.0,
                             "structure": 1.0, "cells": 1.0}
    missed = scores([])
    assert (missed["recall"], missed["structure"], missed["cells"]) == (0.0, 0.0, 0.0)
    extra = scores(truth + [{"bbox": [0, 100, 50, 150], "cells": [cell(0, 0, "x")]}])
    assert (extra["precision"], extra["recall"], extra["cells"]) == (0.5, 1.0, 1.0)
    swapped = [{**truth[0], "cells": [*truth[0]["cells"][:3], cell(1, 1, "85"), cell(1, 2, "90")]}]
    assert (scores(swapped)["structure"], scores(swapped)["cells"]) == (1.0, 0.6)
    unmerged = [{**truth[0], "cells": [cell(0, 0, "Name"), cell(0, 1, "Scores"), cell(0, 2, ""),
                                       *truth[0]["cells"][2:]]}]
    assert (scores(unmerged)["structure"], scores(unmerged)["cells"]) == (0.0, 0.8)
    moved = [{**truth[0], "bbox": [0, 0, 300, 120]}]  # IoU 0.5: not the same table
    assert scores(moved)["recall"] == 0.0 and scores(moved)["precision"] == 0.0
