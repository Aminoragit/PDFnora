# SPDX-License-Identifier: Apache-2.0
"""Uniform native quarter turns preserve column order without OCR or bitmaps."""
from __future__ import annotations

import io
import math

import pytest
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen import canvas

import sailing_pdf
from sailing_pdf import Box, Settings, analyze_pdf
from builders import EMULATED, article_ids


@pytest.mark.parametrize('angle', [90, 180, 270])
@pytest.mark.parametrize('flatten', [False, True])
@pytest.mark.parametrize('columns', [2, 3])
@pytest.mark.parametrize('heading', ['Native column heading', 'Summary'])
def test_native_rotated_columns_keep_logical_order_and_physical_word_boxes(pdf, angle, flatten, columns, heading):
    buffer = io.BytesIO()
    document = canvas.Canvas(buffer, pagesize=(600, 800))
    document.setFont('Helvetica-Bold', 14)
    document.drawCentredString(300, 765, heading)
    document.setFont('Helvetica', 7.8)
    for row in range(10):
        for column in reversed(range(columns)):
            document.drawString(30 + column * (550 / columns), 725 - row * 19,
                f'Article {column * 10 + row + 1:03d}. Every item keeps its order.')
    document.save()
    writer = PdfWriter()
    page = writer.add_page(PdfReader(buffer).pages[0])
    page.rotate(angle)
    if flatten:
        page.transfer_rotation_to_content()
    writer.write(pdf)
    expected = list(range(1, columns * 10 + 1))
    settings = Settings(ocr='off')
    layout = analyze_pdf(pdf, settings=settings)[0]
    assert article_ids(layout.markdown) == expected
    assert layout.markdown.startswith(heading)
    assert layout.kind == 'rotated_text'
    with sailing_pdf.open(pdf, settings=settings) as document:
        page = document[0]
        words = page.get_text('words')
        result = page.extract()
        assert article_ids(result.text) == article_ids(' '.join(word[4] for word in words)) == expected
        assert result.text.startswith(heading)
        assert 'text_orientation_corrected' in result.diagnostics.warnings
        assert not any(warning.startswith('ocr_') for warning in result.diagnostics.warnings)
        assert all(0 <= word[0] < word[2] <= page.rect.x1 and
                   0 <= word[1] < word[3] <= page.rect.y1 for word in words)


def test_native_rotation_exclusions_use_physical_page_coordinates(pdf):
    buffer = io.BytesIO()
    document = canvas.Canvas(buffer, pagesize=(600, 800))
    document.setFont('Helvetica', 10)
    for row in range(12):
        document.drawString(40, 730 - row * 20, f'Article {row + 1:03d}. Native body keeps its sequence.')
    document.save()
    writer = PdfWriter()
    writer.add_page(PdfReader(buffer).pages[0]).rotate(90)
    writer.write(pdf)
    with sailing_pdf.open(pdf, settings=Settings(ocr='off')) as document:
        native = document._load(0)
        try:
            result = sailing_pdf.analyze_page(native, 1, excluded_boxes=(Box(0, 0, 800, 600),))
            assert not result.markdown and not result.lines and not result.paragraphs
        finally:
            native.close()


def test_upright_vertical_letters_do_not_masquerade_as_a_rotated_baseline(pdf):
    document = canvas.Canvas(str(pdf), pagesize=(600, 800))
    document.setFont('Helvetica', 9)
    for number, char in enumerate('VERTICALUPRIGHTTEXT' * 5):
        document.drawString(200, 770 - number * 8, char)
    document.save()
    result = analyze_pdf(pdf, settings=Settings(ocr='off'))[0]
    assert result.kind == 'unsupported_text_direction'
    assert 'text_orientation_corrected' not in result.warnings


@pytest.mark.parametrize('scale', [.001, .01, .1, 1000.])
@pytest.mark.parametrize('angle', [0, 90, 180, 270])
def test_uniform_coordinate_units_do_not_change_native_reading_order(pdf, scale, angle):
    buffer = io.BytesIO()
    document = canvas.Canvas(buffer, pagesize=(600 * scale, 800 * scale), invariant=True)
    document.scale(scale, scale)
    document.setFont('Helvetica-Bold', 14)
    document.drawCentredString(300, 765, 'Summary')
    document.setFont('Helvetica', 7.8)
    for row in range(10):
        for column in (1, 0):
            document.drawString(30 + column * 275, 725 - row * 19,
                f'Article {column * 10 + row + 1:03d}. Every item keeps its order.')
    document.save()
    writer = PdfWriter()
    writer.add_page(PdfReader(buffer).pages[0]).rotate(angle)
    writer.write(pdf)
    with sailing_pdf.open(pdf, settings=Settings(ocr='off')) as document:
        page = document[0]
        result = page.extract()
        assert result.text.startswith('Summary')
        assert article_ids(result.text) == list(range(1, 21))
        words = page.get_text('words')
        assert ' '.join(word[4] for word in words) == ' '.join(result.text.split())
        assert all(0 <= word[0] < word[2] <= page.rect.x1 and
                   0 <= word[1] < word[3] <= page.rect.y1 for word in words)


def test_prose_column_sweep_memory_depends_on_lines_not_page_width():
    import tracemalloc
    from sailing_pdf.paper_columnfix import TextLine, _prose_columns
    lines = [TextLine('The original sentence contains enough prose words.',
                     Box(50000 + column * 300000, 20 * row,
                         200000 + column * 300000, 20 * row + 10))
             for column in range(3) for row in range(12)]
    tracemalloc.start()
    try:
        assert _prose_columns(lines, 1000000, Settings()) == [
            (50000, 200000), (350000, 500000), (650000, 800000)]
        _current, peak = tracemalloc.get_traced_memory()
        assert peak < 1000000
    finally:
        tracemalloc.stop()


@pytest.mark.parametrize('width,memory_mb', [(10000000, 128), (1000000000, 384)])
def test_enormous_native_page_with_stretched_type_stays_bounded_and_intact(pdf, width, memory_mb):
    source = canvas.Canvas(str(pdf), pagesize=(width, 800), invariant=True)
    for row in range(12):
        for column in (2, 1, 0):
            text = source.beginText(width * .05 + column * width * .3, 740 - row * 20)
            text.setFont('Helvetica', 9)
            text.setHorizScale(width * .1)
            text.textLine(f'Article {column * 12 + row + 1:03d}. Every item keeps its order.')
            source.drawText(text)
    source.save()
    # PDFium builds the text page of the 10^9-point page in about 6 s on a fast desktop;
    # CI runners (macOS ones especially) are slower.
    result = sailing_pdf.extract(pdf, tables=False, isolated=True,
        settings=Settings(ocr='off', isolation_memory_mb=memory_mb,
                          isolation_timeout=300 if EMULATED else 30))
    assert article_ids(result.text) == list(range(1, 37))
    assert 'text_scale_normalized' not in result.pages[0].diagnostics.warnings


@pytest.mark.parametrize('scale', [.01, 1.])
@pytest.mark.parametrize('angle', [0, 90, 180, 270])
@pytest.mark.parametrize('words_first', [False, True])
@pytest.mark.parametrize('crop', [False, True])
def test_native_table_cells_order_and_coordinates_survive_unit_scale_and_rotation(pdf, scale, angle, words_first, crop):
    from pypdf.generic import RectangleObject
    expected = (('Code', 'Value'), ('A1', '125.50'), ('B2', '250.75'), ('C3', '350.25'))
    buffer = io.BytesIO()
    source = canvas.Canvas(buffer, pagesize=(600 * scale, 800 * scale), invariant=True)
    source.scale(scale, scale)
    source.setFont('Helvetica', 12)
    source.drawString(40, 760, 'Revenue summary')
    for x in (40, 280, 540):
        source.line(x, 500, x, 620)
    for y in (500, 530, 560, 590, 620):
        source.line(40, y, 540, y)
    for row, values in enumerate(expected):
        for column, value in enumerate(values):
            source.drawString(55 + column * 240, 600 - row * 30, value)
    source.drawString(40, 450, 'End of figures')
    source.save()
    writer = PdfWriter()
    original = writer.add_page(PdfReader(buffer).pages[0])
    if crop:
        original.cropbox = RectangleObject((10 * scale, 100 * scale, 590 * scale, 790 * scale))
    original.rotate(angle)
    writer.write(pdf)
    with sailing_pdf.open(pdf, settings=Settings(ocr='off')) as document:
        page = document[0]
        words = page.get_text('words') if words_first else None
        result = page.extract()
        tables = page.find_tables(strict=True)
        assert len(tables) == 1 and tables[0].rows == expected
        assert [block.type for block in result.blocks] == ['text', 'table', 'text']
        assert result.blocks[0].content == 'Revenue summary'
        assert result.blocks[-1].content == 'End of figures'
        words = page.get_text('words') if words is None else words
        assert ' '.join(word[4] for word in words) == ('Revenue summary ' +
            ' '.join(value for row in expected for value in row) + ' End of figures')
        assert all(0 <= cell.bbox.x0 < cell.bbox.x1 <= page.rect.x1 and
                   0 <= cell.bbox.y0 < cell.bbox.y1 <= page.rect.y1 for cell in tables[0].cells)


@pytest.mark.parametrize('baseline', [0., math.pi, math.pi / 4])
def test_quarter_turn_requires_baseline_to_match_advance_direction(monkeypatch, baseline):
    from types import SimpleNamespace
    from sailing_pdf import _native_geometry
    from sailing_pdf.paper_columnfix import Glyph
    glyphs = [Glyph(i, 'A', 10, i * 12, 18, i * 12 + 10, False) for i in range(64)]
    textpage = SimpleNamespace(raw=None, close=lambda: None)
    page = SimpleNamespace(get_textpage=lambda: textpage, get_rotation=lambda: 0)
    monkeypatch.setattr(_native_geometry.pdfium_raw, 'FPDFText_GetCharAngle', lambda *_: baseline)
    assert _native_geometry._quarter(page, glyphs) is None


@pytest.mark.parametrize('angle', [90, 180, 270])
@pytest.mark.parametrize('flatten', [False, True])
def test_four_single_character_cells_supply_enough_native_rotation_evidence(pdf, angle, flatten):
    buffer = io.BytesIO()
    source = canvas.Canvas(buffer, pagesize=(300, 300), invariant=True)
    for x in (40, 140, 240):
        source.line(x, 40, x, 240)
    for y in (40, 140, 240):
        source.line(40, y, 240, y)
    for char, x, y in (('A', 60, 200), ('B', 160, 200), ('C', 60, 100), ('D', 160, 100)):
        source.drawString(x, y, char)
    source.save()
    writer = PdfWriter()
    rotated = writer.add_page(PdfReader(buffer).pages[0])
    rotated.rotate(angle)
    if flatten:
        rotated.transfer_rotation_to_content()
    writer.write(pdf)
    with sailing_pdf.open(pdf, settings=Settings(ocr='off')) as document:
        page = document[0]
        assert page.find_tables(strict=True)[0].rows == (('A', 'B'), ('C', 'D'))
        assert [word[4] for word in page.get_text('words')] == ['A', 'B', 'C', 'D']
