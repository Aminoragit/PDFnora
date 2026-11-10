# SPDX-License-Identifier: Apache-2.0
"""Reading-frame correction must preserve words, original coordinates and budgets."""
from __future__ import annotations

import math
import random
import io
import os
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont, ImageOps
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

import sailing_pdf
from sailing_pdf import Box, Settings
from sailing_pdf._ocr_geometry import rotate
from test_ocr import executable, scan_font


@pytest.mark.parametrize('angle', [-15, -7, 90, 180, 270])
def test_frame_inverse_preserves_points_and_fits_pixel_budget(angle):
    with Image.new('L', (600, 800), 255) as image:
        normalized, frame = rotate(image, (300, 400), angle, 480000)
        try:
            assert normalized.width * normalized.height <= 480000
            assert image.size == (600, 800) and image.getpixel((0, 0)) == 255
            a, b, c, d, e, f = frame.forward
            aa, bb, cc, dd, ee, ff = frame.backward
            for x, y in ((0, 0), (300, 400), (15, 230)):
                xx, yy = a * x + c * y + e, b * x + d * y + f
                assert math.isclose(aa * xx + cc * yy + ee, x, abs_tol=1e-8)
                assert math.isclose(bb * xx + dd * yy + ff, y, abs_tol=1e-8)
            physical = frame.to_source(Box(0, 0, *frame.size))
            assert physical == Box(0, 0, 300, 400)
        finally:
            normalized.close()


def scanned_geometry(path, angle, *, columns=1, native=False, noise=None):
    expected = []
    with Image.new('L', (1800, 2400), 255) as image:
        draw = ImageDraw.Draw(image)
        for column in range(columns):
            for row in range(8):
                text = f'Cargo {column * 8 + row + 1:03d}: weight {row * 17 + 10}.50 kg.'
                expected.append(text)
                draw.text((100 + column * 850, 300 + row * 220), text, font=scan_font(35), fill=0)
        if noise is not None:
            generator = random.Random(noise)
            for _ in range(18000):
                draw.point((generator.randrange(image.width), generator.randrange(image.height)),
                           fill=generator.randrange(80, 220))
        with image.rotate(angle, expand=True, fillcolor=255, resample=Image.Resampling.BICUBIC) as turned:
            with ImageOps.pad(turned, image.size, color=255) as padded:
                pdf = canvas.Canvas(str(path), pagesize=(600, 800))
                pdf.drawImage(ImageReader(padded), 0, 0, width=600, height=800)
                if native:
                    pdf.setFont('Helvetica', 14)
                    pdf.drawString(35, 770, 'Native cargo heading')
                pdf.save()
    return expected


@pytest.mark.parametrize('angle', [-15, 7, 90, 180, 270])
@pytest.mark.parametrize('columns', [1, 2])
def test_corrected_ocr_preserves_body_words_order_and_original_page_boxes(pdf, angle, columns):
    command = executable()
    if command is None:
        pytest.skip('OCR runtime unavailable')
    expected = scanned_geometry(pdf, angle, columns=columns)
    settings = Settings(ocr_languages='eng', tesseract_command=command)
    with sailing_pdf.open(pdf, settings=settings) as document:
        page = document[0]
        result = page.extract()
        words = page.get_text('words')
        assert ' '.join(result.text.split()) == ' '.join(expected)
        assert ' '.join(word[4] for word in words) == ' '.join(expected)
        assert all(0 <= word[0] < word[2] <= 600 and 0 <= word[1] < word[3] <= 800 for word in words)
        assert page.extract(dpi=144).text == result.text
        assert sum(w.startswith('ocr_orientation_corrected') or w == 'ocr_deskewed'
                   for w in result.diagnostics.warnings)


def test_normal_scan_uses_one_recognition_and_keeps_coordinates(pdf, monkeypatch):
    from sailing_pdf import _ocr
    if executable() is None:
        pytest.skip('OCR runtime unavailable')
    expected = scanned_geometry(pdf, 0)
    real_run, calls = _ocr.run_bounded, []
    def recording(*args, **kwargs):
        calls.append(kwargs['timeout'])
        return real_run(*args, **kwargs)
    monkeypatch.setattr(_ocr, 'run_bounded', recording)
    result = sailing_pdf.extract(pdf, settings=Settings(ocr_languages='eng', ocr_refine=False))
    assert ' '.join(result.text.split()) == ' '.join(expected)
    assert len(calls) == 1


@pytest.mark.parametrize('angle', [90, 180, 270])
def test_native_header_stays_before_rotated_two_column_scan(pdf, angle):
    if executable() is None:
        pytest.skip('OCR runtime unavailable')
    expected = ['Native cargo heading', *scanned_geometry(pdf, angle, columns=2, native=True)]
    with sailing_pdf.open(pdf, settings=Settings(ocr_languages='eng')) as doc:
        page = doc[0]
        result = page.extract()
        assert ' '.join(result.text.split()) == ' '.join(expected)
        assert ' '.join(word[4] for word in page.get_text('words')) == ' '.join(expected)


@pytest.mark.parametrize('words_first', [False, True])
@pytest.mark.parametrize('angle', [90, 180, 270])
def test_native_side_stamp_and_scanned_body_both_survive(pdf, angle, words_first):
    from pypdf import PdfReader, PdfWriter
    if executable() is None:
        pytest.skip('OCR runtime unavailable')
    expected = scanned_geometry(pdf, 0)
    overlay = io.BytesIO()
    stamp = canvas.Canvas(overlay, pagesize=(600, 800))
    stamp.translate(18 if angle == 90 else 590, 250)
    stamp.rotate(angle)
    stamp.setFont('Helvetica', 9)
    stamp.drawString(0, 0, 'Native review stamp')
    stamp.save()
    writer = PdfWriter()
    page = writer.add_page(PdfReader(pdf).pages[0])
    page.merge_page(PdfReader(overlay).pages[0])
    writer.write(pdf)
    with sailing_pdf.open(pdf, settings=Settings(ocr_languages='eng')) as doc:
        page = doc[0]
        words = page.get_text('words') if words_first else None
        result = page.extract()
        words = page.get_text('words') if words is None else words
        assert result.text.count('Native review stamp') == 1
        assert ' '.join(word[4] for word in words).count('Native review stamp') == 1
        body = ' '.join(result.text.replace('Native review stamp', '').split())
        word_body = ' '.join(' '.join(word[4] for word in words).replace('Native review stamp', '').split())
        assert body == word_body == ' '.join(expected)


@pytest.mark.parametrize('seed', [147, 819, 2701])
def test_noisy_scans_keep_digits_punctuation_and_word_order(pdf, seed):
    if executable() is None:
        pytest.skip('OCR runtime unavailable')
    expected = scanned_geometry(pdf, 0, noise=seed)
    with sailing_pdf.open(pdf, settings=Settings(ocr_languages='eng')) as doc:
        page = doc[0]
        result = page.extract()
        assert ' '.join(result.text.split()) == ' '.join(expected)
        assert ' '.join(word[4] for word in page.get_text('words')) == ' '.join(expected)


@pytest.mark.parametrize('failure', ['timeout', 'malformed'])
def test_optional_orientation_failure_retains_initial_text(pdf, monkeypatch, failure):
    from sailing_pdf import _ocr
    scanned_geometry(pdf, 0)
    calls = []
    original = 'Original01234567890123456789'
    def recognition(*_args, **_kwargs):
        calls.append(1)
        if len(calls) == 1:
            return 0, ('level\tblock_num\tpar_num\tline_num\tleft\ttop\twidth\theight\tconf\ttext\n'
                       f'5\t1\t1\t1\t100\t100\t300\t30\t40\t{original}\n').encode()
        if failure == 'timeout':
            raise TimeoutError('process_timeout')
        return 0, b'\xff'
    monkeypatch.setattr(_ocr, 'run_bounded', recognition)
    result = sailing_pdf.extract(pdf, settings=Settings(ocr_languages='eng', ocr_refine=False))
    assert result.text == original
    assert ('ocr_geometry_timeout' if failure == 'timeout' else 'ocr_geometry_failed') in result.pages[0].diagnostics.warnings


def test_despeckle_preserves_black_ink_connected_faint_strokes_and_protected_marks():
    from sailing_pdf._ocr_geometry import despeckle
    with Image.new('L', (300, 300), 255) as image:
        draw = ImageDraw.Draw(image)
        for y in range(3, 297, 5):
            for x in range(3, 297, 5):
                draw.point((x, y), fill=150)
        draw.line((80, 100, 140, 100), fill=150, width=1)
        draw.point((100, 150), fill=0)
        draw.point((150, 150), fill=150)
        cleaned = despeckle(image, [Box(148, 148, 152, 152)])
        assert cleaned is not None
        try:
            assert cleaned.getpixel((3, 3)) == 255
            assert all(cleaned.getpixel((x, 100)) == 150 for x in range(80, 141))
            assert cleaned.getpixel((100, 150)) == 0
            assert cleaned.getpixel((150, 150)) == 150
            assert image.getpixel((3, 3)) == 150
        finally:
            cleaned.close()


def scanned_table(path, angle):
    expected = [['Code', 'Value'], ['A1', '125.50'], ['B2', '250.75'], ['C3', '350.25']]
    with Image.new('L', (1200, 1600), 255) as image:
        draw = ImageDraw.Draw(image)
        for row, values in enumerate(expected):
            for col, value in enumerate(values):
                draw.text((150 + col * 450, 330 + row * 180), value, font=scan_font(48), fill=0)
        for x in (100, 550, 1000):
            draw.line((x, 280, x, 1000), fill=0, width=3)
        for y in range(280, 1001, 180):
            draw.line((100, y, 1000, y), fill=0, width=3)
        with image.rotate(angle, expand=True, fillcolor=255, resample=Image.Resampling.BICUBIC) as rotated:
            with ImageOps.pad(rotated, image.size, color=255) as padded:
                document = canvas.Canvas(str(path), pagesize=(600, 800))
                document.drawImage(ImageReader(padded), 0, 0, width=600, height=800)
                document.save()
    return tuple(tuple(row) for row in expected)


@pytest.mark.parametrize('angle', [0, 7, 90, 180, 270])
def test_rotated_tables_preserve_cells_codes_word_order_and_page_coordinates(pdf, angle):
    if executable() is None:
        pytest.skip('OCR runtime unavailable')
    expected = scanned_table(pdf, angle)
    with sailing_pdf.open(pdf, settings=Settings(ocr_languages='eng')) as document:
        page = document[0]
        result = page.extract()
        found = page.find_tables(strict=True)
        assert len(found) == 1 and found[0].rows == expected
        assert all(0 <= cell.bbox.x0 < cell.bbox.x1 <= 600
                   and 0 <= cell.bbox.y0 < cell.bbox.y1 <= 800 for cell in found[0].cells)
        expected_words = ' '.join(value for row in expected for value in row)
        assert ' '.join(word[4] for word in page.get_text('words')) == expected_words
        if angle == 90:
            isolated = sailing_pdf.extract(pdf, isolated=True, settings=Settings(ocr_languages='eng'))
            assert isolated.pages[0].to_dict() == result.to_dict()


def test_despeckle_work_limit_preserves_input(monkeypatch):
    from sailing_pdf import _ocr_geometry
    monkeypatch.setattr(_ocr_geometry, 'MAX_DESPECKLE_STEPS', 8)
    with Image.new('L', (300, 300), 255) as image:
        draw = ImageDraw.Draw(image)
        for x in range(3, 297, 5):
            for y in range(3, 297, 5):
                draw.point((x, y), fill=150)
        assert _ocr_geometry.despeckle(image) is None
        assert image.getpixel((3, 3)) == 150


@pytest.mark.parametrize('words_first', [False, True])
def test_native_table_and_footer_keep_page_order_around_a_rotated_scan(pdf, tmp_path, words_first):
    from pypdf import PdfReader, PdfWriter, Transformation
    if executable() is None:
        pytest.skip('OCR runtime unavailable')
    body, overlay = tmp_path / 'body.pdf', tmp_path / 'overlay.pdf'
    expected = scanned_geometry(body, 90, columns=2)
    table = [['Part', 'Total'], ['X1', '10.50'], ['Y2', '25.00']]
    document = canvas.Canvas(str(overlay), pagesize=(600, 800))
    document.setFont('Helvetica', 14)
    document.drawString(35, 770, 'Freight summary')
    document.setFont('Helvetica', 12)
    for row, values in enumerate(table):
        for col, value in enumerate(values):
            document.drawString(40 + col * 150, 675 - row * 40, value)
    for x in (30, 180, 330):
        document.line(x, 580, x, 700)
    for y in (580, 620, 660, 700):
        document.line(30, y, 330, y)
    document.drawString(35, 20, 'End of manifest')
    document.save()
    writer = PdfWriter()
    page = writer.add_blank_page(600, 800)
    page.merge_transformed_page(PdfReader(body).pages[0], Transformation().scale(2 / 3).translate(100, 0))
    page.merge_page(PdfReader(overlay).pages[0])
    writer.write(str(pdf))
    with sailing_pdf.open(pdf, settings=Settings(ocr_languages='eng')) as source:
        page = source[0]
        if words_first:
            page.get_text('words')
        result = page.extract()
        assert result.text.startswith('Freight summary') and result.text.endswith('End of manifest')
        assert result.text.index('Part | Total') < result.text.index('Cargo 001:')
        assert len(page.find_tables()) == 1
        expected_words = ' '.join(['Freight summary', *(value for row in table for value in row),
                                   *expected, 'End of manifest'])
        assert ' '.join(word[4] for word in page.get_text('words')) == expected_words


def test_orientation_candidate_cannot_drop_previously_covered_ink():
    from sailing_pdf import TextLine, Word
    from sailing_pdf._ocr_geometry import preserves_ink
    with Image.new('L', (400, 400), 255) as image:
        draw = ImageDraw.Draw(image)
        boxes = [Box(40, 80, 250, 100), Box(40, 180, 250, 200)]
        for box in boxes:
            draw.rectangle((box.x0, box.y0, box.x1, box.y1), fill=0)
        normalized, frame = rotate(image, image.size, 0, 160000)
        try:
            stream = io.BytesIO()
            normalized.save(stream, format='PNG')
            lines = []
            for index, box in enumerate(boxes):
                line = TextLine(str(index), box)
                line.__dict__['words'] = (Word('Content', box),)
                lines.append(line)
            assert preserves_ink(stream.getvalue(), lines, None, lines, frame)
            assert not preserves_ink(stream.getvalue(), lines, None, [lines[0], lines[0]], frame)
        finally:
            normalized.close()


@pytest.mark.parametrize('angle', [7, 15, 90, 180, 270])
def test_korean_geometry_keeps_original_spaces_units_and_word_sequence(pdf, angle):
    font = Path(os.environ.get('SAILING_PDF_TEST_FONT', 'C:/Windows/Fonts/malgun.ttf' if os.name == 'nt'
                               else '/usr/share/fonts/truetype/nanum/NanumGothic.ttf'))
    if executable() is None or not font.is_file():
        pytest.skip('Korean OCR runtime/font unavailable')
    expected = [f'문서 {i:03d}: 정확한 금액 {i * 17}.25원 확인.' for i in range(1, 9)]
    with Image.new('L', (1200, 1600), 255) as image:
        draw = ImageDraw.Draw(image)
        for index, text in enumerate(expected):
            draw.text((70, 200 + index * 135), text, font=ImageFont.truetype(str(font), 34), fill=0)
        with image.rotate(angle, expand=True, fillcolor=255, resample=Image.Resampling.BICUBIC) as turned:
            with ImageOps.pad(turned, image.size, color=255) as padded:
                document = canvas.Canvas(str(pdf), pagesize=(600, 800))
                document.drawImage(ImageReader(padded), 0, 0, width=600, height=800)
                document.save()
    with sailing_pdf.open(pdf, settings=Settings(ocr_languages='kor+eng')) as doc:
        page = doc[0]
        result = page.extract()
        assert ' '.join(result.text.split()) == ' '.join(expected)
        actual_words = ' '.join(word[4] for word in page.get_text('words'))
        assert actual_words == ' '.join(expected)
