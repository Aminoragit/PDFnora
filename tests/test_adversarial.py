# SPDX-License-Identifier: Apache-2.0
"""Resource and data-conservation regressions from the independent stress audit."""
from __future__ import annotations

import io
import sys
from concurrent.futures import Future

import pytest
from PIL import Image
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

import sailing_pdf
from sailing_pdf import Settings
from sailing_pdf import paper_columnfix as core
from sailing_pdf.extraction import _Assets
from test_ocr import executable, scan_font
from builders import EMULATED


@pytest.mark.parametrize('tiles', [6, 12, 24])
@pytest.mark.parametrize('nested', [False, True])
def test_tiled_scans_are_not_mistaken_for_small_logos(pdf, tiles, nested):
    command = executable()
    if command is None:
        pytest.skip('OCR runtime unavailable')
    with Image.new('L', (1200, 1600), 255) as image:
        from PIL import ImageDraw
        draw = ImageDraw.Draw(image)
        for row in range(8):
            draw.text((100, 220 + row * 140), f'Record {row:03d} balance 123.45 units.',
                      font=scan_font(32), fill=0)
        document = canvas.Canvas(str(pdf), pagesize=(600, 800))
        if nested:
            document.beginForm('tiles')
        for index in range(tiles):
            top, bottom = index * 1600 // tiles, (index + 1) * 1600 // tiles
            with image.crop((0, top, 1200, bottom)) as tile:
                document.drawImage(ImageReader(tile), 0, 800 - bottom / 2,
                                   width=600, height=(bottom - top) / 2)
        if nested:
            document.endForm()
            document.doForm('tiles')
        document.save()
    settings = Settings(tesseract_command=command, ocr_languages='eng')
    result = sailing_pdf.extract(pdf, settings=settings, tables=False)
    assert 'ocr_applied' in result.pages[0].diagnostics.warnings
    for row in range(8):
        assert f'Record {row:03d} balance 123.45 units.' in result.text


def test_input_budget_is_checked_before_copying():
    class Oversize(bytearray):
        def __bytes__(self):
            pytest.fail('oversized source copied before rejecting it')
    with pytest.raises(ValueError, match='^pdf_size_limit_exceeded$'):
        core.read_source(Oversize(1024), Settings(max_pdf_bytes=100))


def test_memoryview_budget_counts_bytes_not_elements():
    from array import array
    view = memoryview(array('I', [1] * 32))
    with pytest.raises(ValueError, match='^pdf_size_limit_exceeded$'):
        core.read_source(view, Settings(max_pdf_bytes=64))


def test_short_binary_reads_do_not_truncate_a_pdf(pdf):
    from builders import single_column
    single_column(pdf)
    class ShortReads(io.BytesIO):
        def read(self, size=-1):
            return super().read(min(31, size))
    assert sailing_pdf.extract(ShortReads(pdf.read_bytes())).text == sailing_pdf.extract(pdf).text


def test_endless_short_stream_stops_at_input_limit():
    class Endless:
        calls = 0
        def read(self, size):
            self.calls += 1
            return b'x' * min(17, size)
    source = Endless()
    with pytest.raises(ValueError, match='^pdf_size_limit_exceeded$'):
        core.read_source(source, Settings(max_pdf_bytes=100))
    assert source.calls <= 6


def test_asset_queue_has_a_byte_budget_and_closes_rejected_images(tmp_path, monkeypatch):
    assets = _Assets(tmp_path, Settings())
    monkeypatch.setattr(assets, 'MAX_IN_FLIGHT_BYTES', 100)
    events = []
    class Done:
        def result(self):
            events.append('drain')
        def exception(self):
            return None
    def submit(*_args):
        events.append('submit')
        return Done()
    monkeypatch.setattr(assets._pool, 'submit', submit)
    try:
        assets.original(b'a' * 60, 'jpg')
        assets.original(b'b' * 60, 'jpg')
        assert events == ['submit', 'drain', 'submit']
        failed = Future()
        failed.set_exception(OSError('write failed'))
        assets._pending = [(failed, 60)]
        assets._pending_bytes = 60
        image = Image.new('RGB', (10, 10))
        with pytest.raises(OSError, match='write failed'):
            assets.png(image, 'page-0001.png')
        with pytest.raises(ValueError):
            image.getpixel((0, 0))
    finally:
        assets.finish(raise_errors=False)


def test_annotation_appearance_buffer_is_bounded_before_allocating(monkeypatch):
    from types import SimpleNamespace
    raw = core.pdfium_raw
    monkeypatch.setattr(raw, 'FPDFPage_GetAnnotCount', lambda _: 1)
    monkeypatch.setattr(raw, 'FPDFPage_GetAnnot', lambda *a: 123)
    monkeypatch.setattr(raw, 'FPDFAnnot_HasKey', lambda *a: True)
    monkeypatch.setattr(raw, 'FPDFAnnot_GetSubtype', lambda *a: 0)
    monkeypatch.setattr(raw, 'FPDFPage_CloseAnnot', lambda *a: None)
    def appearance(_annotation, _mode, buffer, _size):
        assert buffer is None, 'appearance copied before rejecting its size'
        return 10_000_000
    monkeypatch.setattr(raw, 'FPDFAnnot_GetAP', appearance)
    with pytest.raises(ValueError, match='^annotation_text_limit_exceeded$'):
        core._appearance_may_add_text(SimpleNamespace(raw=1), Settings(max_chars_per_page=100))


def test_cyclic_appearance_form_has_a_work_limit(monkeypatch):
    raw = core.pdfium_raw
    monkeypatch.setattr(raw, 'FPDFAnnot_GetObjectCount', lambda *a: 1)
    monkeypatch.setattr(raw, 'FPDFAnnot_GetObject', lambda *a: 123)
    monkeypatch.setattr(raw, 'FPDFPageObj_GetType', lambda *a: raw.FPDF_PAGEOBJ_FORM)
    monkeypatch.setattr(raw, 'FPDFFormObj_CountObjects', lambda *a: 1)
    calls = []
    def cyclic(*_args):
        calls.append(1)
        assert len(calls) < 40, 'cyclic appearance traversal is unbounded'
        return 123
    monkeypatch.setattr(raw, 'FPDFFormObj_GetObject', cyclic)
    with pytest.raises(ValueError, match='^annotation_object_limit_exceeded$'):
        core._appearance_objects_have_text(1)


def test_stretched_image_budget_is_checked_before_native_render(pdf, tmp_path, monkeypatch):
    with Image.new('RGB', (1200, 10), 'green') as image:
        document = canvas.Canvas(str(pdf), pagesize=(600, 800))
        document.drawImage(ImageReader(image), 10, 20, width=100, height=100)
        document.save()
    from sailing_pdf._engine import pdfium
    monkeypatch.setattr(pdfium.PdfImage, 'get_bitmap',
                        lambda *a, **k: pytest.fail('stretched bitmap allocated before pixel check'))
    result = sailing_pdf.extract(pdf, tmp_path / 'out', render_pages=False,
                                settings=Settings(ocr='off', max_image_pixels=20000))
    assert 'image_skipped_pixel_limit' in result.pages[0].diagnostics.warnings


def test_tiny_native_lines_preserve_separate_rows(pdf):
    document = canvas.Canvas(str(pdf), pagesize=(600, 800))
    document.setFont('Helvetica', 1)
    expected = []
    for row in range(120):
        text = f'Record {row:03d} balance 123.45 units.'
        expected.append(text)
        document.drawString(35, 760 - row * 1.8, text)
    document.save()
    result = sailing_pdf.extract(pdf, tables=False)
    assert ' '.join(result.text.split()) == ' '.join(expected)


@pytest.mark.skipif(core._native is None, reason='native core unavailable')
def test_equal_height_glyphs_do_not_take_quadratic_time():
    from sailing_pdf._process import run_bounded
    script = (
        "from sailing_pdf import paper_columnfix as c;"
        "glyphs=[c.Glyph(i,'M',i%100,i//100*2,i%100+.5,i//100*2+1) for i in range(300000)];"
        "rows=c._text_rows(glyphs);"
        "assert len(rows)==3000 and all(len(row)==100 for row in rows);print('ok')"
    )
    code, output = run_bounded([sys.executable, '-c', script], b'', timeout=40 if EMULATED else 4,
                               max_bytes=100)
    assert code == 0 and output.strip() == b'ok'


def test_blank_scan_never_starts_an_ocr_process(pdf, monkeypatch):
    from sailing_pdf import _ocr
    monkeypatch.setattr(sailing_pdf._ocr_runtime, 'command', lambda _: ['unused-ocr-command'])
    with Image.new('L', (1200, 1600), 255) as image:
        document = canvas.Canvas(str(pdf), pagesize=(600, 800))
        document.drawImage(ImageReader(image), 0, 0, width=600, height=800)
        document.save()
    monkeypatch.setattr(_ocr, 'run_bounded', lambda *a, **k: pytest.fail('blank bitmap started OCR'))
    result = sailing_pdf.extract(pdf, tables=False)
    assert result.text == ''
    assert 'ocr_no_text' in result.pages[0].diagnostics.warnings


def test_repeated_scan_probes_have_a_glyph_work_budget(monkeypatch):
    from types import SimpleNamespace
    from sailing_pdf import _ocr
    raw = core.pdfium_raw
    page = SimpleNamespace(raw=1, get_bbox=lambda: (0, 0, 600, 800), get_rotation=lambda: 0)
    monkeypatch.setattr(raw, 'FPDFPage_CountObjects', lambda *a: 20000)
    monkeypatch.setattr(raw, 'FPDFPage_GetObject', lambda *a: 1)
    monkeypatch.setattr(raw, 'FPDFPageObj_GetType', lambda *a: raw.FPDF_PAGEOBJ_IMAGE)
    def bounds(_obj, *coords):
        for value, coord in zip((0, 0, 600, 800), coords):
            coord.value = value
        return True
    monkeypatch.setattr(raw, 'FPDFPageObj_GetBounds', bounds)
    calls = []
    def covered(*_args):
        calls.append(1)
        return False
    monkeypatch.setattr(_ocr, '_uncovered_scan', covered)
    memo = {}
    assert not _ocr.needs_full_page(page, Settings(), memo, [None] * 400000)
    assert len(calls) <= 10
    assert memo['ocr_probe_warning'] == 'ocr_object_limit_exceeded'


def test_overlapping_distinct_glyphs_preserve_input_when_work_budget_is_spent(monkeypatch):
    from sailing_pdf import _reading_order
    monkeypatch.setattr(_reading_order, 'MAX_GLYPH_COMPARISONS', 8)
    glyphs = [core.Glyph(i, chr(0x400 + i), 10, 10, 20, 20) for i in range(100)]
    kept, duplicates, overlap = _reading_order.clean_glyphs(glyphs)
    assert kept is glyphs and duplicates == 0 and overlap


@pytest.mark.skipif(core._native is None, reason='native core unavailable')
@pytest.mark.parametrize('pattern', ['equal', 'ascending', 'descending', 'organ_pipe', 'sawtooth'])
def test_native_median_partitions_match_python(pattern, monkeypatch):
    n = 5001
    values = {
        'equal': lambda i: 10.,
        'ascending': lambda i: 2 + i / 1000,
        'descending': lambda i: 2 + (n - i) / 1000,
        'organ_pipe': lambda i: 2 + min(i, n - i) / 1000,
        'sawtooth': lambda i: 2 + i % 37 / 10,
    }[pattern]
    glyphs = [core.Glyph(i, 'M', i % 100, i // 100 * 3, i % 100 + .5,
                         i // 100 * 3 + values(i)) for i in range(n)]
    accelerated = [[g.index for g in row] for row in core._text_rows(glyphs)]
    monkeypatch.setattr(core, '_native', None)
    reference = [[g.index for g in row] for row in core._text_rows(glyphs)]
    assert accelerated == reference


def test_sideways_word_boxes_are_flagged_even_with_high_confidence():
    from sailing_pdf import Box, TextLine, Word, _ocr
    line = TextLine('Record balance units', Box(10, 10, 70, 100))
    line.__dict__['words'] = tuple(Word(text, Box(10 + i * 20, 10, 20 + i * 20, 100))
                                  for i, text in enumerate(('Record', 'balance', 'units', '12345')))
    assert _ocr._non_horizontal([line])
    line.__dict__['words'] = tuple(Word(text, Box(10, i * 20, 100, i * 20 + 10))
                                  for i, text in enumerate(('Record', 'balance', 'units', '12345')))
    assert not _ocr._non_horizontal([line])


def test_native_body_does_not_hide_separate_tiled_scan_region(pdf):
    from sailing_pdf import _ocr
    from sailing_pdf.extraction import page_glyphs
    document = canvas.Canvas(str(pdf), pagesize=(600, 800))
    document.setFont('Helvetica', 13)
    for row in range(32):
        document.drawString(30, 780 - row * 14, 'Native text ' + 'accurate body ' * 6 + f'{row:02d}')
    with Image.new('L', (1200, 100), 180) as tile:
        for index in range(6):
            document.drawImage(ImageReader(tile), 0, index * 50, width=600, height=50)
    document.save()
    with sailing_pdf.open(pdf) as source:
        page = source._load(0, text_only=True)
        try:
            glyphs = page_glyphs(page, source.settings, {})[0]
            assert not _ocr._uncovered_scan(core.Box(0, 0, 600, 800), glyphs, 600, 800)
            assert _ocr.needs_full_page(page, source.settings, {}, glyphs)
        finally:
            page.close()
