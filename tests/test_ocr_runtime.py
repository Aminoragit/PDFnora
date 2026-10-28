# SPDX-License-Identifier: Apache-2.0
"""Pip's default OCR runtime, offline models, process boundaries and fallbacks."""
from __future__ import annotations

import hashlib
import io
import os
import sys
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from test_ocr import scanned

import sailing_pdf
from sailing_pdf import Settings, _ocr, _ocr_runtime
from sailing_pdf._process import run_bounded


def test_default_runtime_and_models_need_no_path_or_environment(monkeypatch):
    monkeypatch.setenv('PATH', '')
    monkeypatch.setenv('TESSDATA_PREFIX', '/not/a/model/directory')
    monkeypatch.setattr(_ocr_runtime, '_native_unavailable', False)
    monkeypatch.setattr(_ocr_runtime.importlib.util, 'find_spec', lambda name: object())
    settings = Settings()
    assert settings.ocr_languages == 'kor+eng' and settings.tesseract_command == 'auto'
    assert _ocr_runtime.command(settings) == [sys.executable, str(Path(_ocr_runtime.__file__).with_name('_tesseract.py'))]
    expected = {'eng': '7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2',
                'kor': '6b85e11d9bbf07863b97b3523b1b112844c43e713df8b66418a081fd1060b3b2'}
    for language, digest in expected.items():
        assert hashlib.sha256((_ocr_runtime.TESSDATA / (language + '.traineddata')).read_bytes()).hexdigest() == digest
    assert (_ocr_runtime.TESSDATA / 'LICENSE').is_file()
    assert (_ocr_runtime.TESSDATA / 'NOTICE').is_file()


def test_native_runtime_failure_reuses_existing_engine_with_the_same_deadline(pdf, monkeypatch):
    scanned(pdf)
    monkeypatch.setattr(_ocr_runtime, '_native_unavailable', False)
    monkeypatch.setattr(_ocr_runtime.importlib.util, 'find_spec', lambda name: object())
    monkeypatch.setattr(_ocr_runtime, 'external_command', lambda *args: ['existing-tesseract'])
    calls = []
    def run(command, payload, **kwargs):
        calls.append((command, kwargs))
        if len(calls) == 1:
            return 77, b''
        return 0, (b'level\tpage_num\tblock_num\tpar_num\tline_num\tleft\ttop\twidth\theight\tconf\ttext\n'
                   b'5\t1\t1\t1\t1\t10\t20\t30\t20\t99\tLOCAL\n')
    monkeypatch.setattr(_ocr, 'run_bounded', run)
    page = sailing_pdf.extract(pdf).pages[0]
    assert 'LOCAL' in page.text and 'ocr_runtime_fallback' in page.diagnostics.warnings
    assert len(calls) == 2 and calls[1][0][0] == 'existing-tesseract'
    assert 0 < calls[1][1]['timeout'] <= calls[0][1]['timeout']
    assert calls[1][0][calls[1][0].index('--tessdata-dir') + 1] == str(_ocr_runtime.TESSDATA)
    assert _ocr_runtime.command(Settings()) == ['existing-tesseract']


def test_pip_runtime_recognizes_with_empty_path_and_invalid_external_data(pdf, monkeypatch):
    monkeypatch.setattr(_ocr_runtime, '_native_unavailable', False)
    monkeypatch.setenv('PATH', '')
    monkeypatch.setenv('TESSDATA_PREFIX', '/missing/external/tessdata')
    prefix = _ocr_runtime.command(Settings())
    assert prefix is not None
    code, _ = run_bounded([*prefix, '--version'], b'', timeout=20, max_bytes=4096)
    if code == 77:
        pytest.skip('Host application-control policy blocks the OCR dependency DLL')
    assert code == 0
    monkeypatch.setattr(_ocr_runtime, 'external_command', lambda *args: pytest.fail('external runtime requested'))
    scanned(pdf)
    result = sailing_pdf.extract(pdf)
    assert 'LOCAL OCR TEST 12345' in result.text
    assert 'ocr_runtime_fallback' not in result.pages[0].diagnostics.warnings
    isolated = sailing_pdf.extract(pdf, isolated=True)
    assert isolated.text == result.text


def test_pip_runtime_korean_and_english_use_the_packaged_models(pdf, monkeypatch):
    font_path = next((p for p in (Path(os.environ.get('SAILING_PDF_TEST_FONT', '')),
        Path('C:/Windows/Fonts/malgun.ttf'), Path('/usr/share/fonts/truetype/nanum/NanumGothic.ttf')) if p.is_file()), None)
    if font_path is None:
        pytest.skip('A Korean fixture font is required')
    monkeypatch.setattr(_ocr_runtime, '_native_unavailable', False)
    prefix = _ocr_runtime.command(Settings())
    code, _ = run_bounded([*prefix, '--version'], b'', timeout=20, max_bytes=4096)
    if code == 77:
        pytest.skip('Host application-control policy blocks the OCR dependency DLL')
    with Image.new('L', (1800, 1000), 255) as image:
        ImageDraw.Draw(image).text((100, 250), '한국어 문서 인식 English OCR 12345',
                                  font=ImageFont.truetype(str(font_path), 60), fill=0)
        writer = canvas.Canvas(str(pdf), pagesize=(900, 500))
        writer.drawImage(ImageReader(image), 0, 0, 900, 500)
        writer.save()
    monkeypatch.setenv('PATH', '')
    monkeypatch.setenv('TESSDATA_PREFIX', '/missing/external/tessdata')
    result = sailing_pdf.extract(pdf)
    assert '한국어 문서 인식' in result.text and 'English OCR 12345' in result.text


@pytest.mark.parametrize('invalid_image', [True, False])
def test_private_runtime_rejects_invalid_images_and_cumulative_pixel_overflow(invalid_image):
    prefix = _ocr_runtime.command(Settings())
    code, _ = run_bounded([*prefix, '--version'], b'', timeout=20, max_bytes=4096)
    if code == 77:
        pytest.skip('Host application-control policy blocks the OCR dependency DLL')
    assert code == 0
    payload = b'invalid image'
    if not invalid_image:
        with Image.new('L', (32, 32), 255) as image, io.BytesIO() as stream:
            image.save(stream, format='TIFF', save_all=True, append_images=[image.copy()])
            payload = stream.getvalue()
    code, output = run_bounded([*prefix, 'stdin', 'stdout'], payload, timeout=20,
        max_bytes=4096, env=dict(os.environ, SAILING_PDF_OCR_PIXEL_LIMIT='1500'))
    assert code == 1
    assert b'invalid image' not in output
