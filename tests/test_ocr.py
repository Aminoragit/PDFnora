# SPDX-License-Identifier: Apache-2.0
"""OCR quality fixtures and deterministic failure/resource regression tests."""
from __future__ import annotations

import os
import importlib.util
import shutil
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

import sailing_pdf
from sailing_pdf import Settings
from sailing_pdf import _ocr, _ocr_runtime


def scan_font(size):
    import reportlab
    candidates = (Path("C:/Windows/Fonts/arial.ttf"),
                  Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
                  Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
                  Path(reportlab.__file__).parent / "fonts" / "Vera.ttf")
    return ImageFont.truetype(str(next(p for p in candidates if p.is_file())), size)


def scanned(path, *, native=False, text="LOCAL OCR TEST 12345"):
    image = Image.new("L", (1200, 1600), "white")
    font = scan_font(40)
    draw = ImageDraw.Draw(image)
    draw.text((100, 300), text, font=font, fill="black")
    draw.text((100, 420), "Accurate local document reading.", font=font, fill="black")
    pdf = canvas.Canvas(str(path), pagesize=(600, 800))
    pdf.drawImage(ImageReader(image), 0, 0, width=600, height=800)
    if native:
        pdf.setFont("Helvetica", 16)
        pdf.drawString(50, 750, "Native heading")
    pdf.save()
    image.close()
    return path


def executable():
    return (os.environ.get("SAILING_PDF_TEST_TESSERACT") or shutil.which("tesseract")
            or ("C:/Program Files/Tesseract-OCR/tesseract.exe" if
                os.path.isfile("C:/Program Files/Tesseract-OCR/tesseract.exe") else None)
            or ("auto" if importlib.util.find_spec("tesserocr") is not None else None))


def test_native_text_never_starts_ocr(pdf, monkeypatch):
    from builders import single_column
    single_column(pdf)
    monkeypatch.setattr(_ocr, "run_bounded", lambda *a, **k: pytest.fail("unexpected OCR"))
    assert "Paragraph line" in sailing_pdf.extract(pdf, tables=False).text


def test_korean_syllable_fragments_use_geometry_for_spacing():
    from sailing_pdf import Box, Word
    words = [Word("문서", Box(0, 0, 20, 20)), Word("처", Box(30, 0, 40, 20)),
             Word("리", Box(42, 0, 52, 20)), Word("와", Box(54, 0, 64, 20)),
             Word("인식", Box(75, 0, 95, 20))]
    assert _ocr._word_text(words) == "문서 처리와 인식"


def test_ocr_line_ids_do_not_merge_columns_or_break_sentences():
    from collections import Counter
    from sailing_pdf import Box, Word

    def words(text, x, y):
        return [Word(value, Box(x + i * 20, y, x + i * 20 + 17, y + 8))
                for i, value in enumerate(text.split())]

    # Row one was merged across a gutter by the OCR engine. Row two was
    # fragmented inside each sentence instead. Both must yield complete lines.
    groups = [words("Item 101. Left body.", 10, 10) + words("Item 201. Right body.", 180, 10),
              words("Item 102.", 10, 40), words("Left body.", 50, 40),
              words("Item 202.", 180, 40), words("Right body.", 220, 40)]
    lines = _ocr._reconstruct_lines(groups)
    assert [line.text for line in lines] == ["Item 101. Left body.", "Item 201. Right body.",
                                           "Item 102. Left body.", "Item 202. Right body."]
    assert Counter(w.text for line in lines for w in line.words) == Counter(
        w.text for group in groups for w in group)


def test_typewritten_double_spaces_do_not_become_false_columns():
    from sailing_pdf import Box, Word
    # Real NBS typewritten reports use large punctuation spaces but shallow ink
    # bounds. An inline list number must stay after the preceding clause.
    words = [Word("threefold:", Box(10, 10, 66, 18)),
             Word("(1)", Box(93, 10, 109, 19)),
             Word("to", Box(121, 10, 134, 18)),
             Word("trace", Box(143, 10, 176, 18))]
    lines = _ocr._reconstruct_lines([words])
    assert [line.text for line in lines] == ["threefold: (1) to trace"]
    assert tuple(lines[0].words) == tuple(words)


@pytest.mark.parametrize("nested", [False, True])
def test_long_native_header_cannot_hide_a_scanned_body(pdf, nested):
    command = executable()
    if not command:
        pytest.skip("Tesseract not installed")
    image = Image.new("L", (1200, 1200), "white")
    ImageDraw.Draw(image).text((100, 200), "LOCAL OCR TEST 12345", font=scan_font(40), fill=0)
    doc = canvas.Canvas(str(pdf), pagesize=(600, 800))
    doc.setFont("Helvetica", 10)
    heading = "A native heading with enough text to exceed the former OCR character cutoff."
    doc.drawString(40, 750, heading)
    if nested:
        doc.beginForm("scan")
        doc.drawImage(ImageReader(image), 0, 0, width=600, height=600)
        doc.endForm()
        doc.saveState()
        doc.translate(0, 100)
        doc.doForm("scan")
        doc.restoreState()
    else:
        doc.drawImage(ImageReader(image), 0, 100, width=600, height=600)
    doc.save()
    image.close()
    with sailing_pdf.open(pdf, settings=Settings(tesseract_command=command)) as document:
        page = document[0]
        result = page.extract()
        assert heading in result.text and "LOCAL OCR TEST 12345" in result.text
        assert "LOCAL" in {word[4] for word in page.get_text("words")}
    assert "LOCAL OCR TEST 12345" in sailing_pdf.extract(pdf, tables=False,
        settings=Settings(tesseract_command=command)).text


def test_small_logo_does_not_reload_the_heavy_page_or_start_ocr(pdf, monkeypatch):
    logo = Image.new("L", (50, 50), 0)
    doc = canvas.Canvas(str(pdf), pagesize=(600, 800))
    doc.drawImage(ImageReader(logo), 20, 20, width=30, height=30)
    doc.setFont("Helvetica", 12)
    for row in range(12):
        doc.drawString(40, 740 - row * 25, "Native body text must stay on the fast extraction path.")
    doc.save()
    logo.close()
    original, loads = sailing_pdf.document.Document._load, []

    def recording(document, index, text_only=False):
        loads.append(text_only)
        return original(document, index, text_only)

    monkeypatch.setattr(sailing_pdf.document.Document, "_load", recording)
    monkeypatch.setattr(_ocr, "run_bounded", lambda *a, **k: pytest.fail("unexpected OCR"))
    assert "Native body text" in sailing_pdf.extract(pdf, tables=False).text
    assert loads == [True]


def test_thick_raster_borders_do_not_duplicate_panel_owners():
    with Image.new("L", (600, 800), 255) as image:
        draw = ImageDraw.Draw(image)
        for x, y in ((20, 30), (350, 30), (20, 450), (350, 450)):
            draw.rectangle((x, y, x + 230, y + 300), outline=0, width=5)
        _horizontal, _vertical, panels = _ocr._layout_hints(image, (600, 800))
    assert len(panels) == 4


@pytest.mark.parametrize("budget,enlarged", [(2_000_000, True), (500_000, False)])
def test_small_low_resolution_print_respects_pixel_budget_and_coordinates(pdf, monkeypatch, budget, enlarged):
    image = Image.new("L", (600, 800), 255)
    draw = ImageDraw.Draw(image)
    for row in range(12):
        draw.text((30, 80 + row * 25), "Small printed text in a low resolution scan.",
                  font=scan_font(10), fill=0)
    doc = canvas.Canvas(str(pdf), pagesize=(600, 800))
    doc.drawImage(ImageReader(image), 0, 0, width=600, height=800)
    doc.save()
    image.close()
    sizes = []
    monkeypatch.setattr(_ocr_runtime.shutil, "which", lambda _: "tesseract")

    def recognized(command, data, **kwargs):
        import io
        with Image.open(io.BytesIO(data)) as png:
            sizes.append(png.size)
        return 0, (b"level\tblock_num\tpar_num\tline_num\tleft\ttop\twidth\theight\tconf\ttext\n"
                   b"5\t1\t1\t1\t60\t60\t30\t20\t95\tTest\n")

    monkeypatch.setattr(_ocr, "run_bounded", recognized)
    page = sailing_pdf.extract(pdf, tables=False, settings=Settings(max_ocr_pixels=budget)).pages[0]
    assert sizes == [(1200, 1600) if enlarged else (600, 800)]
    assert "ocr_low_resolution" in page.diagnostics.warnings
    assert ("ocr_upscaled" in page.diagnostics.warnings) is enlarged
    assert page.blocks[0].rect.x0 == (30 if enlarged else 60)


def test_missing_optional_engine_is_explicit(pdf):
    scanned(pdf)
    settings = Settings(tesseract_command="sailing-pdf-missing-tesseract")
    page = sailing_pdf.extract(pdf, settings=settings).pages[0]
    assert page.text == ""
    assert "ocr_unavailable" in page.diagnostics.warnings
    with pytest.raises(RuntimeError, match="^ocr_unavailable$"):
        sailing_pdf.extract(pdf, settings=Settings(ocr="force", tesseract_command=settings.tesseract_command))
    assert "ocr_unavailable" not in sailing_pdf.extract(pdf, settings=Settings(ocr="off")).pages[0].diagnostics.warnings


def test_timeout_is_reported_and_native_text_preserved(pdf, monkeypatch):
    scanned(pdf, native=True)
    monkeypatch.setattr(_ocr_runtime.shutil, "which", lambda _: "tesseract")

    def timeout(*args, **kwargs):
        raise TimeoutError("process_timeout")

    monkeypatch.setattr(_ocr, "run_bounded", timeout)
    page = sailing_pdf.extract(pdf).pages[0]
    assert page.text == "Native heading"
    assert "ocr_timeout" in page.diagnostics.warnings


def test_ocr_pixel_budget_is_checked_before_rendering(pdf, monkeypatch):
    scanned(pdf)
    monkeypatch.setattr(_ocr_runtime.shutil, "which", lambda _: "tesseract")
    monkeypatch.setattr(_ocr, "run_bounded", lambda *a, **k: pytest.fail("unexpected OCR"))
    page = sailing_pdf.extract(pdf, settings=Settings(max_ocr_pixels=10)).pages[0]
    assert "ocr_pixel_limit_exceeded" in page.diagnostics.warnings


@pytest.mark.parametrize("native", [False, True])
def test_real_scan_text_words_cache_and_dpi(pdf, monkeypatch, native):
    command = executable()
    if not command:
        pytest.skip("Tesseract not installed")
    scanned(pdf, native=native)
    original, calls = _ocr.run_bounded, []

    def recording(*args, **kwargs):
        calls.append(kwargs)
        return original(*args, **kwargs)

    monkeypatch.setattr(_ocr, "run_bounded", recording)
    with sailing_pdf.open(pdf, settings=Settings(tesseract_command=command)) as doc:
        page = doc[0]
        first = page.extract()
        second = page.extract(dpi=144)
        words = page.get_text("words")
        assert first.text == second.text
        assert "LOCAL OCR TEST 12345" in first.text
        assert "Accurate local document reading." in first.text
        assert sum(w[4] == "LOCAL" for w in words) == 1
        assert all(0 <= w[0] < w[2] <= 600 and 0 <= w[1] < w[3] <= 800 for w in words)
        assert len(calls) == 1
        assert calls[0]["env"]["OMP_THREAD_LIMIT"] == "1"
        assert "ocr_applied" in first.diagnostics.warnings
        if native:
            assert first.text.count("Native heading") == 1


def test_blank_page_does_not_require_ocr(pdf, monkeypatch):
    doc = canvas.Canvas(str(pdf))
    doc.showPage()
    doc.save()
    monkeypatch.setattr(_ocr_runtime.shutil, "which", lambda _: pytest.fail("unexpected OCR probe"))
    page = sailing_pdf.extract(pdf, tables=False).pages[0]
    assert page.text == "" and page.diagnostics.warnings == ("no_text_layer",)


def test_real_korean_scan(pdf):
    command = executable()
    data = os.environ.get("SAILING_PDF_TEST_TESSDATA")
    font = Path(os.environ.get("SAILING_PDF_TEST_FONT", "C:/Windows/Fonts/malgun.ttf" if os.name == "nt"
                              else "/usr/share/fonts/truetype/nanum/NanumGothic.ttf"))
    if not command or not data or not font.is_file():
        pytest.skip("Korean OCR requires SAILING_PDF_TEST_TESSDATA and a Korean test font")
    from benchmarks.resilience import KOREAN, _cer, _scan
    _scan(pdf, KOREAN, font)
    result = sailing_pdf.extract(pdf, settings=Settings(tesseract_command=command,
        tessdata_dir=data, ocr_languages="kor+eng"))
    assert _cer(KOREAN, result.text) <= 0.10


def test_real_korean_two_columns_do_not_use_vertical_fragment_segmentation(pdf):
    import re
    command = executable()
    data = os.environ.get("SAILING_PDF_TEST_TESSDATA")
    font_path = Path(os.environ.get("SAILING_PDF_TEST_FONT", "C:/Windows/Fonts/malgun.ttf" if os.name == "nt"
                                   else "/usr/share/fonts/truetype/nanum/NanumGothic.ttf"))
    if not command or not data or not font_path.is_file():
        pytest.skip("Korean OCR requires SAILING_PDF_TEST_TESSDATA and a Korean test font")
    template = "Item {}. 문서의 순서와 내용을 확인합니다."
    with Image.new("L", (1800, 2400), 255) as image:
        draw = ImageDraw.Draw(image)
        font = ImageFont.truetype(str(font_path), 30)
        for col in range(2):
            for row in range(16):
                draw.text((90 + col * 900, 160 + row * 95), template.format(701 + col * 16 + row),
                          font=font, fill=0)
        doc = canvas.Canvas(str(pdf), pagesize=(600, 800))
        doc.drawImage(ImageReader(image), 0, 0, width=600, height=800)
        doc.save()
    result = sailing_pdf.extract(pdf, tables=False, settings=Settings(tesseract_command=command,
        tessdata_dir=data, ocr_languages="kor+eng"))
    assert [int(value) for value in re.findall(r"Item\s+(\d{3})[.,]", result.text)] == list(range(701, 733))
    from benchmarks.resilience import _cer
    assert _cer(" ".join(template.format(i) for i in range(701, 733)), result.text) <= 0.10


def test_real_scan_columns_use_thr_and_preserve_all_lines(pdf):
    import re
    command = executable()
    if not command:
        pytest.skip("Tesseract not installed")
    image = Image.new("L", (1800, 2400), "white")
    draw = ImageDraw.Draw(image)
    font = scan_font(28)
    draw.text((500, 80), "Reading order of two columns", font=font, fill=0)
    for x, start in ((90, 101), (1000, 201)):
        for row in range(8):
            draw.text((x, 250 + row * 70), f"Article {start + row}. Each column stays together.",
                      font=font, fill=0)
    pdf_doc = canvas.Canvas(str(pdf), pagesize=(600, 800))
    pdf_doc.drawImage(ImageReader(image), 0, 0, width=600, height=800)
    pdf_doc.save()
    image.close()
    page = sailing_pdf.extract(pdf, tables=False, settings=Settings(tesseract_command=command)).pages[0]
    assert [int(value) for value in re.findall(r"Article\s+(\d+)\.", page.text)] == [
        *range(101, 109), *range(201, 209)]
    assert page.diagnostics.reading_order_strategy == "thr-hierarchical-1"
    assert all(block.reading_zone_path and block.reading_order for block in page.blocks)
    assert all(block.source == "ocr" for block in page.blocks)


def test_cached_ocr_keeps_native_table_words(pdf):
    command = executable()
    if not command:
        pytest.skip("Tesseract not installed")
    image = Image.new("L", (1200, 1000), "white")
    ImageDraw.Draw(image).text((100, 200), "LOCAL OCR TEST 12345", font=scan_font(40), fill=0)
    doc = canvas.Canvas(str(pdf), pagesize=(600, 800))
    doc.drawImage(ImageReader(image), 0, 300, width=600, height=500)
    doc.setFont("Helvetica", 10)
    for x in (40, 180, 320, 460):
        doc.line(x, 80, x, 200)
    for y in (80, 120, 160, 200):
        doc.line(40, y, 460, y)
    for row in range(3):
        for col in range(3):
            doc.drawString(50 + col * 140, 100 + row * 40, f"V{row}{col}")
    doc.save()
    image.close()
    with sailing_pdf.open(pdf, settings=Settings(tesseract_command=command)) as document:
        page = document[0]
        result = page.extract()
        assert any(b.type == "table" for b in result.blocks)
        words = {word[4] for word in page.get_text("words")}
        assert {f"V{row}{col}" for row in range(3) for col in range(3)} <= words
        assert "LOCAL" in words
        assert page.extract(dpi=144).text == result.text


@pytest.mark.parametrize("kwargs", [dict(ocr="invalid"), dict(ocr_dpi=True), dict(ocr_dpi=301),
    dict(ocr_timeout=float("inf")), dict(ocr_languages="--config"), dict(max_ocr_pixels=0),
    dict(ocr_min_confidence=float("nan")), dict(isolation_timeout=0), dict(isolation_memory_mb=False),
    dict(ocr_refine=1)])
def test_invalid_ocr_and_isolation_settings(kwargs):
    with pytest.raises(ValueError, match="^invalid_settings$"):
        Settings(**kwargs)
