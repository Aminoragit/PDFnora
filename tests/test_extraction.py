# SPDX-License-Identifier: Apache-2.0
"""Extraction contract: tables, images, assets, coordinates, passwords and limits."""
from __future__ import annotations

import json
import subprocess
import sys

import pytest
from PIL import Image
from pypdf import PdfReader, PdfWriter
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

import sailing_pdf
from sailing_pdf import Settings, analyze_pdf
from builders import (
    HEIGHT, REPO_ROOT, WIDTH, article_ids, paper, ruled_table, single_column,
)


def test_two_column_contract_and_render(pdf, tmp_path):
    paper(pdf)
    result = sailing_pdf.extract(pdf, tmp_path / "out")
    page = result.pages[0]
    assert result.engine == "pdfium"
    assert page.diagnostics.kind == "two_column"
    assert article_ids(page.text) == list(range(1, 21))
    assert page.width_px > 0 and page.height_px > 0
    assert (tmp_path / "out" / "page-0001.png").is_file()
    assert json.loads((tmp_path / "out" / "document.json").read_text("utf-8"))["schema_version"] == 1


def test_block_order_does_not_depend_on_dpi(pdf, tmp_path):
    # Image tops 0.5 pt apart: the same pixel row at 96 DPI, different rows at 150 DPI.
    document = canvas.Canvas(str(pdf), pagesize=A4)
    for color, x, top in (("red", 300, 99.5), ("blue", 100, 100.0)):
        document.drawImage(ImageReader(Image.new("RGB", (8, 8), color)),
                           x, HEIGHT - top - 10, width=10, height=10)
    document.save()
    orders = {}
    for dpi in (72, 96, 150, 300):
        result = sailing_pdf.extract(pdf, tmp_path / f"out{dpi}", dpi=dpi, render_pages=False)
        orders[dpi] = [b.image_path for b in result.pages[0].blocks]
        assert [b.bbox for b in result.pages[0].blocks] == [
            sailing_pdf.extraction.bbox_pixels(b.rect, dpi, (result.pages[0].width_px,
                                                             result.pages[0].height_px))
            for b in result.pages[0].blocks]
    assert len(orders[96]) == 2 and all(order == orders[96] for order in orders.values())


def test_export_without_document_files(pdf, tmp_path):
    paper(pdf)
    with sailing_pdf.open(pdf) as document:
        result = document.extract(tmp_path / "out", dpi=150, document_files=False)
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == ["page-0001.png"]
    assert result.pages[0].image_path == "page-0001.png"
    assert result.text == sailing_pdf.extract(pdf).text


def test_ruled_table_excluded_from_text(pdf):
    ruled_table(pdf)
    blocks = sailing_pdf.extract(pdf).pages[0].blocks
    tables = [block for block in blocks if block.type == "table"]
    assert len(tables) == 1
    assert "Cell-0-0" in tables[0].content
    assert tables[0].rows[1][2] == "Cell-1-2"
    assert not any("Cell-0-0" in block.content for block in blocks if block.type == "text")


def test_heading_below_a_centred_table_follows_it(pdf):
    # A short heading under a centred table does not overlap it horizontally; on a
    # one-column page it must still be read after the table, not before it.
    document = canvas.Canvas(str(pdf), pagesize=A4)
    document.setFont("Helvetica", 14)
    document.drawString(60, HEIGHT - 60, "Invoice heading above the table")
    document.setFont("Helvetica", 10)
    for x in (180, 280, 380):
        document.line(x, HEIGHT - 200, x, HEIGHT - 100)
    for y in (100, 125, 150, 175, 200):
        document.line(180, HEIGHT - y, 380, HEIGHT - y)
    for row in range(4):
        for column in range(2):
            document.drawString(190 + column * 100, HEIGHT - 117 - row * 25, f"Cell-{row}-{column}")
    document.setFont("Helvetica", 12)
    document.drawString(60, HEIGHT - 240, "Notes")
    document.setFont("Helvetica", 10)
    for row in range(3):
        document.drawString(60, HEIGHT - 290 - row * 14,
                            f"Note line {row} runs across the page under the table and the heading.")
    document.save()
    blocks = sailing_pdf.extract(pdf, render_pages=False, extract_images=False).pages[0].blocks
    order = ["table" if b.type == "table" else b.content.split()[0] for b in blocks]
    assert order.index("Invoice") < order.index("table") < order.index("Notes") < order.index("Note")


def test_slide_frame_keeps_paragraphs_as_text(pdf):
    document = canvas.Canvas(str(pdf), pagesize=A4)
    document.rect(30, 30, WIDTH - 60, HEIGHT - 60)
    document.setFont("Helvetica", 10)
    for row in range(6):
        document.drawString(50, HEIGHT - 80 - row * 20,
                            f"Frame paragraph {row:02d} is ordinary text, not a table.")
    document.save()
    page = sailing_pdf.extract(pdf).pages[0]
    assert not any(block.type == "table" for block in page.blocks)
    assert "Frame paragraph 00" in page.text


def test_partly_clipped_glyphs_have_visible_pixel_boxes(pdf, tmp_path):
    document = canvas.Canvas(str(pdf), pagesize=(300, 300))
    document.setFont("Helvetica", 20)
    document.drawString(-4, 290, "Partly outside page")
    document.save()
    page = sailing_pdf.extract(pdf, tmp_path / "out").pages[0]
    assert page.blocks
    for block in page.blocks:
        box = block.bbox
        assert box.x >= 0 and box.y >= 0
        assert box.x + box.w <= page.width_px and box.y + box.h <= page.height_px


def test_repeated_image_is_stored_once(pdf, tmp_path):
    image = Image.new("RGB", (12, 12), "blue")
    document = canvas.Canvas(str(pdf), pagesize=A4)
    for _ in range(2):
        document.drawImage(ImageReader(image), 80, 200, width=24, height=24)
        document.showPage()
    document.save()
    result = sailing_pdf.extract(pdf, tmp_path / "out")
    first = next(b for b in result.pages[0].blocks if b.type == "image")
    second = next(b for b in result.pages[1].blocks if b.type == "image")
    assert first.image_path == second.image_path
    assert len(list((tmp_path / "out").glob("image-*.png"))) == 1


def test_embedded_jpeg_is_kept_byte_for_byte(pdf, tmp_path):
    photo = tmp_path / "photo.jpg"
    Image.new("RGB", (64, 48), "orange").save(photo, quality=90)
    document = canvas.Canvas(str(pdf), pagesize=A4)
    document.drawImage(str(photo), 100, 500, width=128, height=96)
    document.save()
    result = sailing_pdf.extract(pdf, tmp_path / "out", render_pages=False)
    block = next(b for b in result.pages[0].blocks if b.type == "image")
    assert block.image_path.endswith(".jpg")
    assert (tmp_path / "out" / block.image_path).read_bytes() == photo.read_bytes()


def test_password_is_required_and_never_decrypted_to_disk(pdf, tmp_path):
    single_column(pdf)
    writer = PdfWriter()
    writer.add_page(PdfReader(pdf).pages[0])
    writer.encrypt("test-only-password")
    encrypted = tmp_path / "encrypted.pdf"
    with encrypted.open("wb") as stream:
        writer.write(stream)
    with pytest.raises(ValueError, match="pdf_password_required"):
        analyze_pdf(encrypted)
    with pytest.raises(ValueError, match="pdf_password_invalid"):
        analyze_pdf(encrypted, password="wrong")
    before = set(tmp_path.iterdir())
    assert "Paragraph" in sailing_pdf.extract(encrypted, password="test-only-password").text
    assert before == set(tmp_path.iterdir())


def test_limits_fail_instead_of_truncating(pdf):
    paper(pdf, pages=2)
    with pytest.raises(ValueError, match="page_limit_exceeded"):
        analyze_pdf(pdf, Settings(max_pages=1))
    with pytest.raises(ValueError, match="char_limit_exceeded"):
        analyze_pdf(pdf, Settings(max_chars_per_page=1))
    with pytest.raises(ValueError, match="pdf_size_limit_exceeded"):
        analyze_pdf(pdf, Settings(max_pdf_bytes=1))


@pytest.mark.parametrize("value", [0, -1, True, 1.5, float("nan")])
def test_invalid_settings_are_rejected(value):
    with pytest.raises(ValueError, match="invalid_settings"):
        Settings(max_pages=value)


def test_failed_export_removes_only_its_own_files(pdf, tmp_path):
    document = canvas.Canvas(str(pdf), pagesize=A4)
    for color in ("red", "green"):
        image = Image.new("RGB", (8, 8), color)
        document.drawImage(ImageReader(image), 80, 200, width=24, height=24)
        document.showPage()
    document.save()
    output = tmp_path / "out"
    with pytest.raises(ValueError, match="image_limit_exceeded"):
        sailing_pdf.extract(pdf, output, settings=Settings(max_images=1))
    assert not output.exists()
    existing = tmp_path / "existing"
    existing.mkdir()
    with pytest.raises(ValueError, match="image_limit_exceeded"):
        sailing_pdf.extract(pdf, existing, settings=Settings(max_images=1))
    assert existing.is_dir() and not any(existing.iterdir())
    nested = tmp_path / "new" / "parents" / "out"
    with pytest.raises(ValueError, match="image_limit_exceeded"):
        sailing_pdf.extract(pdf, nested, settings=Settings(max_images=1))
    assert not (tmp_path / "new").exists()  # parents this call created are removed too
    sailing_pdf.extract(pdf, nested)
    assert (nested / "document.json").is_file()
    blocker = tmp_path / "file"
    blocker.write_text("not a directory")
    with pytest.raises(ValueError, match="invalid_output_directory"):
        sailing_pdf.extract(pdf, blocker / "out")


def test_output_directory_must_be_new_or_empty(pdf, tmp_path):
    single_column(pdf)
    output = tmp_path / "out"
    output.mkdir()
    (output / "keep.txt").write_text("user data")
    with pytest.raises(ValueError, match="output_directory_not_empty"):
        sailing_pdf.extract(pdf, output)
    assert (output / "keep.txt").read_text() == "user data"


def test_page_access(pdf):
    paper(pdf, pages=3)
    with sailing_pdf.open(pdf) as document:
        assert len(document) == document.page_count == 3
        assert document[-1].number == 2
        assert [page.number for page in document] == [0, 1, 2]
        with pytest.raises(IndexError):
            document[3]
        with pytest.raises(TypeError):
            document["0"]
    with pytest.raises(ValueError, match="document_closed"):
        document.page_count


def test_cli_errors_never_expose_passwords_or_paths(tmp_path):
    missing = tmp_path / "secret-name.pdf"
    process = subprocess.run([sys.executable, "-B", "-m", "sailing_pdf", str(missing),
                              "--password-stdin"],
                             input=b"DO-NOT-EXPOSE\n", capture_output=True, cwd=REPO_ROOT, timeout=60)
    assert process.returncode == 1
    assert json.loads(process.stderr) == {"ok": False, "error": {"code": "pdf_not_found"}}
    assert b"DO-NOT-EXPOSE" not in process.stdout + process.stderr
    assert b"secret-name" not in process.stdout + process.stderr


def test_cli_markdown_output(pdf):
    paper(pdf)
    process = subprocess.run([sys.executable, "-B", "-m", "sailing_pdf", str(pdf)],
                             capture_output=True, cwd=REPO_ROOT, timeout=60)
    assert process.returncode == 0, process.stderr
    assert article_ids(process.stdout.decode("utf-8")) == list(range(1, 21))


def test_json_is_built_within_its_byte_limit(pdf, tmp_path):
    from dataclasses import asdict
    from sailing_pdf import Block, Box, Diagnostics, DocumentResult, PageResult, PixelBox
    text = "한글 표 ✓ — ascii"
    page = PageResult(1, 100.0, 100.0, 134, 134, 0, text, (
        Block("text", PixelBox(0, 0, 10, 10), text, text, rect=Box(0, 0, 7.5, 7.5)),),
        Diagnostics("single_column", 1.0, None, ("note",)))
    result = DocumentResult(96, (page,), "engine")
    for indent in (2, None):
        expected = json.dumps(asdict(result), ensure_ascii=False, indent=indent)
        size = len(expected.encode("utf-8"))
        assert result.to_json(indent=indent, max_bytes=size) == expected
        with pytest.raises(ValueError, match="output_limit_exceeded"):
            result.to_json(indent=indent, max_bytes=size - 1)
    ruled_table(pdf)
    extracted = sailing_pdf.extract(pdf, tmp_path / "out")
    written = (tmp_path / "out" / "document.json").read_text("utf-8")
    assert written == extracted.to_json() == json.dumps(extracted.to_dict(), ensure_ascii=False, indent=2)
    size = len(written.encode("utf-8"))
    sailing_pdf.extract(pdf, tmp_path / "fits", settings=Settings(max_json_bytes=size))
    with pytest.raises(ValueError, match="output_limit_exceeded"):
        sailing_pdf.extract(pdf, tmp_path / "over", settings=Settings(max_json_bytes=size - 1))
    assert not (tmp_path / "over").exists()  # no partial document.json, no page images
