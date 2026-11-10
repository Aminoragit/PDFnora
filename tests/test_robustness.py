# SPDX-License-Identifier: Apache-2.0
"""Regression tests for failure modes found by adversarial review.

Each case is a place where a dependency (PDFium, pypdfium2, pdfplumber/pdfminer)
behaves in a way that previously broke sailing_pdf.
"""
from __future__ import annotations

import io
import json
import pickle
import subprocess
import sys
import textwrap

import pytest
from PIL import Image
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

import sailing_pdf
from sailing_pdf import Settings
from builders import HEIGHT, REPO_ROOT, article_ids, paper, ruled_table, single_column


def test_threads_are_serialized_instead_of_crashing(tmp_path):
    # PDFium is not thread-safe: unserialized calls deadlocked, raised access
    # violations or aborted the interpreter. Run in a child so a crash is a failure.
    paths = [paper(tmp_path / f"doc{n}.pdf", pages=3) for n in range(3)]
    script = textwrap.dedent(f"""
        from concurrent.futures import ThreadPoolExecutor
        import sailing_pdf
        paths = {[str(p) for p in paths]!r}

        def work(i):
            with sailing_pdf.open(paths[i % len(paths)]) as document:
                total = 0
                for page in document:
                    total += len(page.get_text()) + len(page.get_text("words"))
                    with page.get_pixmap(dpi=36) as pixmap:
                        total += pixmap.width
                return total

        with ThreadPoolExecutor(8) as pool:
            print(len(set(pool.map(work, range(48)))))
    """)
    process = subprocess.run([sys.executable, "-B", "-c", script],
                             capture_output=True, cwd=REPO_ROOT, timeout=300)
    assert process.returncode == 0, process.stderr.decode(errors="replace")[-2000:]
    assert process.stdout.strip() == b"1"


def _without_xref(source):
    data = source.read_bytes()
    damaged = source.with_name("damaged.pdf")
    damaged.write_bytes(data[:data.rfind(b"xref")])
    return damaged


def test_damaged_xref_keeps_text_and_tables(pdf):
    # PDFium rebuilds a missing xref table; pdfminer-based stacks refuse the file.
    damaged = _without_xref(ruled_table(pdf))
    with sailing_pdf.open(damaged) as document:
        assert document[0].find_tables()[0].rows[2][1] == "Cell-2-1"
    paper_damaged = _without_xref(paper(pdf.with_name("paper.pdf")))
    assert article_ids(sailing_pdf.extract(paper_damaged).text) == list(range(1, 21))


def test_document_without_pages_is_closed_again(pdf, monkeypatch):
    # PDFium parses this file but finds no pages. The document used to stay open, and
    # with it the file: on Windows it could not be deleted until the process ended.
    from pypdf import PdfWriter
    from sailing_pdf import paper_columnfix

    with pdf.open("wb") as stream:
        PdfWriter().write(stream)
    closed = []
    close = paper_columnfix.pdfium_raw.FPDF_CloseDocument
    monkeypatch.setattr(paper_columnfix.pdfium_raw, "FPDF_CloseDocument",
                        lambda handle: (closed.append(handle), close(handle))[1])
    for source in (pdf, pdf.read_bytes()):
        with pytest.raises(ValueError, match="pdf_open_failed"):
            sailing_pdf.open(source)
    assert len(closed) == 2
    pdf.unlink()


def test_table_detection_error_is_a_page_warning(pdf, monkeypatch):
    ruled_table(pdf)

    def broken(*_args, **_kwargs):
        raise RuntimeError("pdfminer parse error")

    monkeypatch.setattr("sailing_pdf.extraction.find_tables", broken)
    page = sailing_pdf.extract(pdf).pages[0]
    assert "Cell-0-0" in page.text
    assert "table_detection_failed" in page.diagnostics.warnings


def test_large_page_text_needs_no_render_budget(tmp_path):
    # 14000 pt is within the PDF page size limit (CAD sheets, banners).
    huge = single_column(tmp_path / "huge.pdf", size=(14000, 14000), rows=3)
    with sailing_pdf.open(huge) as document:
        assert "Paragraph line 00" in document[0].get_text()
        with pytest.raises(ValueError, match="page_pixel_limit_exceeded"):
            document[0].get_pixmap()


def _form_image_pdf(path):
    image = Image.new("RGB", (20, 20), "red")
    document = canvas.Canvas(str(path), pagesize=A4)
    document.beginForm("logo")
    document.drawImage(ImageReader(image), 0, 0, width=40, height=40)
    document.endForm()
    document.beginForm("header")
    document.translate(100, 0)
    document.doForm("logo")
    document.endForm()
    document.saveState()
    document.translate(300, 500)
    document.doForm("logo")
    document.restoreState()
    document.saveState()
    document.translate(50, 700)
    document.doForm("header")
    document.restoreState()
    document.save()
    return path


def test_form_xobject_images_are_placed_on_the_page(pdf, tmp_path):
    # pypdfium2 returns bounds of nested objects in the form's own space.
    _form_image_pdf(pdf)
    page = sailing_pdf.extract(pdf, tmp_path / "out", dpi=72, render_pages=False).pages[0]
    rects = sorted((round(b.rect.x0), round(b.rect.y0)) for b in page.blocks if b.type == "image")
    assert rects == [(150, round(HEIGHT - 740)), (300, round(HEIGHT - 540))]


def test_title_does_not_depend_on_dpi(pdf):
    document = canvas.Canvas(str(pdf), pagesize=A4)
    document.setFont("Helvetica-Bold", 14)
    document.drawString(50, HEIGHT - 60, "Short Heading")
    document.setFont("Helvetica", 10)
    for row in range(10):
        document.drawString(50, HEIGHT - 240 - row * 14,
                            f"Body text line number {row} of the sample document page.")
    document.save()
    titles = {sailing_pdf.extract(pdf, dpi=dpi).pages[0].title for dpi in (36, 96, 300)}
    assert titles == {"Short Heading"}


def test_pixmap_format_follows_extension(pdf, tmp_path):
    single_column(pdf)
    with sailing_pdf.open(pdf) as document, document[0].get_pixmap(dpi=36) as pixmap:
        pixmap.save(tmp_path / "page.jpg")
        pixmap.save(tmp_path / "page.png")
        assert pixmap.tobytes("png").startswith(b"\x89PNG")
        with pytest.raises(ValueError, match="unsupported_image_format"):
            pixmap.save(tmp_path / "page.unknown")
        with pytest.raises(FileExistsError):
            pixmap.save(tmp_path / "page.png")
    assert (tmp_path / "page.jpg").read_bytes()[:3] == b"\xff\xd8\xff"
    assert not (tmp_path / "page.unknown").exists()


def test_bytes_and_stream_input_match_path_input(pdf):
    ruled_table(pdf)
    data = pdf.read_bytes()
    expected = sailing_pdf.extract(pdf).text
    assert sailing_pdf.extract(data).text == expected
    assert sailing_pdf.extract(io.BytesIO(data)).text == expected
    with sailing_pdf.open(stream=data, filetype="pdf") as document:
        assert document.name == ""
        assert len(document[0].find_tables()) == 1
    with pytest.raises(ValueError, match="pdf_size_limit_exceeded"):
        sailing_pdf.open(data, settings=Settings(max_pdf_bytes=len(data) - 1))
    with pytest.raises(TypeError):
        sailing_pdf.open(pdf, stream=data)


def test_words_follow_reading_order_and_include_tables(pdf, tmp_path):
    paper(pdf)
    with sailing_pdf.open(pdf) as document:
        words = document[0].get_text("words")
    text = " ".join(word[4] for word in words)
    assert article_ids(text) == list(range(1, 21))
    width, height = A4
    assert all(0 <= x0 < x1 <= width + 1 and 0 <= y0 < y1 <= height + 1
               for x0, y0, x1, y1, *_ in words)
    assert words[0][5:] == (0, 0, 0)
    table = ruled_table(tmp_path / "table.pdf")
    with sailing_pdf.open(table) as document:
        assert "Cell-2-1" in [word[4] for word in document[0].get_text("words")]


def test_blocks_use_point_coordinates(pdf):
    ruled_table(pdf)
    with sailing_pdf.open(pdf) as document:
        blocks = document[0].get_text("blocks")
    assert len(blocks) == 1
    x0, y0, x1, y1, content, number, block_type = blocks[0]
    assert (round(x0), round(y0), round(x1), round(y1)) == (50, 60, 500, 180)
    assert "Cell-3-2" in content and number == 0 and block_type == 0


def test_metadata_and_toc(pdf):
    document = canvas.Canvas(str(pdf), pagesize=A4)
    document.setTitle("Sailing Test")
    document.setAuthor("Tester")
    for number in range(2):
        document.drawString(50, 700, f"Chapter {number + 1}")
        document.bookmarkPage(f"c{number}")
        document.addOutlineEntry(f"Chapter {number + 1}", f"c{number}", level=0)
        document.showPage()
    document.save()
    with sailing_pdf.open(pdf) as opened:
        assert opened.metadata["title"] == "Sailing Test"
        assert opened.metadata["author"] == "Tester"
        assert opened.get_toc() == [[1, "Chapter 1", 1], [1, "Chapter 2", 2]]


@pytest.fixture
def worker_calls(monkeypatch):
    import sailing_pdf.extraction as extraction
    calls = []
    original = extraction._run_workers

    def recording(document, workers, *args):
        calls.append(workers)
        return original(document, workers, *args)

    monkeypatch.setattr(extraction, "_run_workers", recording)
    return calls


def test_worker_processes_match_single_process(pdf, tmp_path, worker_calls):
    paper(pdf, pages=39, form=True)
    single = sailing_pdf.extract(pdf, tmp_path / "one")
    parallel = sailing_pdf.extract(pdf, tmp_path / "two", workers=3)
    assert parallel.to_dict() == single.to_dict()
    assert sorted(p.name for p in (tmp_path / "one").iterdir()) == \
        sorted(p.name for p in (tmp_path / "two").iterdir())
    assert sailing_pdf.extract(pdf.read_bytes(), workers=2).text == single.text
    assert worker_calls == [3, 2]
    with pytest.raises(ValueError, match="invalid_workers"):
        sailing_pdf.extract(pdf, workers=0)


class _CallsPrint:
    def __reduce__(self):
        return print, ("a worker result ran code in the parent",)


@pytest.mark.parametrize("payload", [
    ("ok", _CallsPrint()),
    ("ok", ([], ["../outside.txt"], 0, 0)),
    ("ok", (["not a page"], [], 0, 0)),
    ("error", ValueError("an exception object")),
])
def test_worker_output_is_data_not_code(payload, capsys):
    import pickle
    from sailing_pdf.extraction import _worker_result
    with pytest.raises((pickle.UnpicklingError, ValueError, TypeError)):
        _worker_result(pickle.dumps(payload))
    assert capsys.readouterr().out == ""


def test_worker_errors_keep_their_kind_and_code():
    import json
    from sailing_pdf._worker import report
    from sailing_pdf.extraction import _worker_result
    for error, expected in ((ValueError("image_limit_exceeded"), ValueError),
                            (FileNotFoundError("missing"), OSError),
                            (sailing_pdf._engine.PdfiumError("pdfium"), RuntimeError),
                            (LookupError("other"), RuntimeError)):
        kind, code = report(error)
        status, rebuilt = _worker_result(json.dumps(dict(status="error", kind=kind, code=code)).encode())
        assert status == "error" and type(rebuilt) is expected and str(rebuilt) == str(error)


def test_few_pages_skip_worker_start_up(pdf, worker_calls):
    paper(pdf, pages=5)
    assert article_ids(sailing_pdf.extract(pdf, workers=8).text) == list(range(1, 101))
    assert worker_calls == []


@pytest.fixture
def files_written_by_workers(monkeypatch):
    """Workers that wrote a page and part of an image before they were stopped."""
    from sailing_pdf import extraction
    real = extraction._WorkerOutputs.exchange
    names = ("page-0001.png", f"image-{'0' * 64}.png")

    def exchange(self, process, job):
        directory = pickle.loads(job)["directory"]
        for name in names if directory else ():
            (directory / name).write_bytes(b"partial")
        return real(self, process, job)

    monkeypatch.setattr(extraction._WorkerOutputs, "exchange", exchange)
    return names


def test_workers_past_their_timeout_are_stopped(pdf, tmp_path, worker_calls,
                                                files_written_by_workers):
    paper(pdf, pages=40)
    output = tmp_path / "out"
    with pytest.raises(TimeoutError, match="worker_timeout"):
        sailing_pdf.extract(pdf, output, workers=2, render_pages=False,
                            settings=Settings(worker_timeout=0.01))
    assert worker_calls == [2]
    assert not output.exists()  # with the files the workers had written
    assert sailing_pdf.extract(pdf, workers=2, settings=Settings(worker_timeout=600)).text
    for value in (0, -1, True, float("inf"), "5"):
        with pytest.raises(ValueError, match="invalid_settings"):
            Settings(worker_timeout=value)


def test_interrupted_workers_leave_no_files(pdf, tmp_path, monkeypatch, files_written_by_workers):
    from sailing_pdf import extraction

    def interrupted(futures, timeout=None):
        raise KeyboardInterrupt

    paper(pdf, pages=40)
    monkeypatch.setattr(extraction, "wait", interrupted)
    existing = tmp_path / "existing"
    existing.mkdir()
    with pytest.raises(KeyboardInterrupt):
        sailing_pdf.extract(pdf, existing, workers=2, render_pages=False)
    assert existing.is_dir() and not any(existing.iterdir())


def test_worker_results_count_against_the_json_limit(pdf, tmp_path, worker_calls):
    paper(pdf, pages=40)
    limited = Settings(max_json_bytes=20_000)
    with pytest.raises(ValueError, match="output_limit_exceeded"):
        sailing_pdf.extract(pdf, workers=2, settings=limited)
    output = tmp_path / "out"
    with pytest.raises(ValueError, match="output_limit_exceeded"):
        sailing_pdf.extract(pdf, output, workers=2, render_pages=False, settings=limited)
    assert worker_calls == [2, 2] and not output.exists()
    # A result that fits its JSON limit travels at about half that size.
    result = sailing_pdf.extract(pdf, workers=1)
    fitting = Settings(max_json_bytes=len(result.to_json().encode("utf-8")))
    assert sailing_pdf.extract(pdf, workers=2, settings=fitting).to_dict() == result.to_dict()


def test_worker_failure_cleans_up_written_files(pdf, tmp_path, worker_calls):
    document = canvas.Canvas(str(pdf), pagesize=A4)
    for page in range(12):
        image = Image.new("RGB", (8, 8), (page * 20, 0, 0))
        document.drawImage(ImageReader(image), 80, 200, width=24, height=24)
        document.showPage()
    document.save()
    output = tmp_path / "out"
    with pytest.raises(ValueError, match="image_limit_exceeded"):
        sailing_pdf.extract(pdf, output, workers=2, settings=Settings(max_images=6))
    assert worker_calls == [2]
    assert not output.exists()


def test_text_between_a_table_frame_and_its_cells_is_kept_once(pdf):
    # An L-shaped grid: its bounding box covers an area no cell does. Text there
    # used to be dropped from the prose and missing from the table.
    document = canvas.Canvas(str(pdf), pagesize=A4)
    document.setFont("Helvetica", 9)
    for y, x1 in ((700, 350), (680, 350), (660, 250)):
        document.line(50, y, x1, y)
    for x, y0 in ((50, 660), (150, 660), (250, 660), (350, 680)):
        document.line(x, y0, x, 700)
    for text, x, y in (("A1", 60, 687), ("B1", 160, 687), ("C1", 260, 687),
                       ("A2", 60, 667), ("B2", 160, 667), ("Beside", 270, 667)):
        document.drawString(x, y, text)
    document.save()
    page = sailing_pdf.extract(pdf).pages[0]
    tables = [b for b in page.blocks if b.type == "table"]
    assert len(tables) == 1 and tables[0].rows[0] == ("A1", "B1", "C1")
    assert page.text.count("Beside") == 1
    with sailing_pdf.open(pdf) as opened:
        words = [word[4] for word in opened[0].get_text("words")]
    assert sorted(words) == ["A1", "A2", "B1", "B2", "Beside", "C1"]


def test_filled_form_values_are_read_in_place(pdf, tmp_path):
    document = canvas.Canvas(str(pdf), pagesize=A4)
    document.setFont("Helvetica", 11)
    document.drawString(50, 760, "Applicant name:")
    document.acroForm.textfield(name="applicant", value="Jane Q Example", x=160, y=752,
                                width=200, height=18, borderWidth=0)
    document.drawString(50, 730, "City:")
    document.acroForm.textfield(name="city", value="Seoul", x=160, y=722,
                                width=200, height=18, borderWidth=0)
    document.save()
    original = pdf.read_bytes()
    text = sailing_pdf.extract(pdf, tmp_path / "out").text
    assert text.splitlines()[:3] == ["Applicant name: Jane Q Example", "", "City: Seoul"]
    assert pdf.read_bytes() == original  # Only the in-memory copy is flattened.
    with sailing_pdf.open(pdf) as opened:
        assert "Jane" in [word[4] for word in opened[0].get_text("words")]


def _annotate(pdf, *annotations):
    """Add annotations ``(subtype, rect, appearance content, forms)`` with /AP streams."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import (ArrayObject, DecodedStreamObject, DictionaryObject,
                               FloatObject, NameObject)

    def form(content, rect, xobjects=None):
        font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                                 NameObject("/Subtype"): NameObject("/Type1"),
                                 NameObject("/BaseFont"): NameObject("/Helvetica")})
        resources = DictionaryObject({NameObject("/Font"): DictionaryObject(
            {NameObject("/Helv"): writer._add_object(font)})})
        if xobjects:
            resources[NameObject("/XObject")] = DictionaryObject(
                {NameObject(name): ref for name, ref in xobjects.items()})
        stream = DecodedStreamObject()
        stream.set_data(content.encode())
        stream.update({NameObject("/Type"): NameObject("/XObject"),
                       NameObject("/Subtype"): NameObject("/Form"),
                       NameObject("/BBox"): ArrayObject(FloatObject(v) for v in rect),
                       NameObject("/Resources"): resources})
        return writer._add_object(stream)

    writer = PdfWriter(clone_from=PdfReader(pdf))
    for subtype, rect, content, nested in annotations:
        xobjects = {name: form(body, rect) for name, body in (nested or {}).items()}
        annotation = DictionaryObject({
            NameObject("/Type"): NameObject("/Annot"),
            NameObject("/Subtype"): NameObject(subtype),
            NameObject("/Rect"): ArrayObject(FloatObject(v) for v in rect),
            NameObject("/AP"): DictionaryObject(
                {NameObject("/N"): form(content, rect, xobjects)})})
        writer.add_annotation(page_number=0, annotation=annotation)
    with pdf.open("wb") as stream:
        writer.write(stream)


def test_annotation_shapes_are_not_flattened_into_tables(pdf):
    # A reviewer's rectangles drawn as a grid over plain text are markup, not table
    # rulings, and add no characters, so the page is read as it is.
    document = canvas.Canvas(str(pdf), pagesize=A4)
    document.setFont("Helvetica", 11)
    for text, x, y in (("A1", 60, 687), ("B1", 160, 687), ("A2", 60, 667), ("B2", 160, 667)):
        document.drawString(x, y, text)
    document.save()
    grid = "0 0 1 RG 1 w 50 660 m 250 660 l 50 680 m 250 680 l 50 700 m 250 700 l " \
           "50 660 m 50 700 l 150 660 m 150 700 l 250 660 m 250 700 l S"
    _annotate(pdf, ("/Square", (40, 650, 260, 710), "q /Fm0 Do Q", {"/Fm0": grid}))
    page = sailing_pdf.extract(pdf).pages[0]
    assert not [b for b in page.blocks if b.type == "table"]
    assert sorted(page.text.split()) == ["A1", "A2", "B1", "B2"]


def test_annotation_text_is_read_in_place(pdf):
    # Text drawn by an appearance, directly or inside a nested form, joins the page.
    document = canvas.Canvas(str(pdf), pagesize=A4)
    document.setFont("Helvetica", 11)
    document.drawString(50, 760, "Reviewed body text")
    document.save()
    _annotate(pdf,
              ("/FreeText", (50, 700, 300, 720), "BT /Helv 11 Tf 52 705 Td (Margin note) Tj ET",
               None),
              ("/Stamp", (50, 640, 300, 660), "q /Fm0 Do Q",
               {"/Fm0": "BT /Helv 11 Tf 52 645 Td (Approved stamp) Tj ET"}))
    text = sailing_pdf.extract(pdf).text
    assert "Reviewed body text" in text
    assert "Margin note" in text and "Approved stamp" in text


def test_short_pages_keep_their_text(pdf):
    # Labels and banners: ordinary glyphs are taller than a fifth of the page.
    document = canvas.Canvas(str(pdf), pagesize=(200, 50))
    document.setFont("Helvetica", 14)
    document.drawString(10, 18, "Shipping label 0042")
    document.save()
    assert sailing_pdf.extract(pdf).text == "Shipping label 0042"


def test_crop_box_outside_media_box_falls_back_to_media_box(pdf, tmp_path):
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import RectangleObject
    single_column(pdf, rows=3)
    page = PdfReader(pdf).pages[0]
    page.cropbox = RectangleObject([600, 900, 600, 900])  # empty, outside the page
    writer = PdfWriter()
    writer.add_page(page)
    broken = tmp_path / "crop.pdf"
    with broken.open("wb") as stream:
        writer.write(stream)
    assert "Paragraph line 00" in sailing_pdf.extract(broken, tmp_path / "out").text


def test_page_box_fallbacks_when_pdfium_reports_an_empty_box():
    from types import SimpleNamespace
    from sailing_pdf.paper_columnfix import DEFAULT_PAGE_BOX, page_box, page_size

    def fake(bbox, media, rotation=0):
        return SimpleNamespace(get_bbox=lambda: bbox, get_mediabox=lambda: media,
                               get_rotation=lambda: rotation)

    empty = (600.0, 800.0, 600.0, 800.0)
    assert page_box(fake(empty, (0.0, 0.0, 600.0, 800.0))) == (0.0, 0.0, 600.0, 800.0)
    assert page_box(fake(empty, (0.0, 0.0, 0.0, 0.0))) == DEFAULT_PAGE_BOX
    assert page_size(fake(empty, (0.0, 0.0, 600.0, 800.0), rotation=90)) == (800.0, 600.0)


def test_one_oversized_image_or_page_is_skipped_not_fatal(pdf, tmp_path):
    document = canvas.Canvas(str(pdf), pagesize=A4)
    document.drawString(50, 800, "Text next to a large picture")
    document.drawImage(ImageReader(Image.new("RGB", (300, 300), "green")), 80, 300,
                       width=200, height=200)
    document.save()
    result = sailing_pdf.extract(pdf, tmp_path / "out",
                                 settings=Settings(max_image_pixels=10_000, max_page_pixels=10_000))
    page = result.pages[0]
    assert page.text == "Text next to a large picture"
    assert {"image_skipped_pixel_limit", "page_not_rendered"} <= set(page.diagnostics.warnings)
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == ["document.json", "document.md"]


def test_unloadable_page_becomes_a_placeholder(pdf, monkeypatch):
    from sailing_pdf._engine import pdfium_raw
    paper(pdf, pages=3)
    original = pdfium_raw.FPDF_LoadPage

    def broken_second_page(document, index):
        # PDFium returns no page; every page path (the helpers' or the text-only one) sees it.
        return None if index == 1 else original(document, index)

    monkeypatch.setattr(pdfium_raw, "FPDF_LoadPage", broken_second_page)
    result = sailing_pdf.extract(pdf)
    assert [p.diagnostics.kind for p in result.pages] == ["two_column", "unreadable", "two_column"]
    assert result.pages[1].diagnostics.warnings == ("page_load_failed",)
    assert article_ids(result.text) == list(range(1, 21)) + list(range(41, 61))
    with sailing_pdf.open(pdf) as document, pytest.raises(ValueError, match="page_load_failed"):
        document[1].get_text("words")


def test_files_of_a_worker_that_died_are_cleaned_up(pdf, tmp_path, monkeypatch):
    import sailing_pdf.extraction as extraction
    paper(pdf, pages=12)
    real_result, calls = extraction._worker_result, []

    def first_worker_lost(data):
        calls.append(1)
        if len(calls) == 1:
            raise EOFError("no result from a crashed worker")
        return real_result(data)

    monkeypatch.setattr(extraction, "_worker_result", first_worker_lost)
    output = tmp_path / "out"
    with pytest.raises(RuntimeError, match="worker_process_failed"):
        sailing_pdf.extract(pdf, output, workers=2)
    assert not output.exists()


def test_cli_stderr_stays_json_only_on_success(pdf, tmp_path):
    # pdfminer logs parser warnings for some reportlab forms; the CLI must not leak them.
    _form_image_pdf(pdf)
    process = subprocess.run([sys.executable, "-B", "-m", "sailing_pdf", str(pdf),
                              "-o", str(tmp_path / "out")],
                             capture_output=True, cwd=REPO_ROOT, timeout=60)
    assert process.returncode == 0
    assert process.stderr == b""
    assert json.loads(process.stdout) == {"ok": True, "pages": 1}
