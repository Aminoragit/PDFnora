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


def test_ruled_table_excluded_from_text(pdf):
    ruled_table(pdf)
    blocks = sailing_pdf.extract(pdf).pages[0].blocks
    tables = [block for block in blocks if block.type == "table"]
    assert len(tables) == 1
    assert "Cell-0-0" in tables[0].content
    assert tables[0].rows[1][2] == "Cell-1-2"
    assert not any("Cell-0-0" in block.content for block in blocks if block.type == "text")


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
