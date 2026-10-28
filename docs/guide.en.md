# User guide

[← README](../README.en.md) · [Benchmarks](benchmarks.en.md) · [한국어](guide.md) · **English** · [简体中文](guide.zh-CN.md) · [日本語](guide.ja.md)

- [Installation](#installation)
- [Export output](#export-output)
- [API](#api)
- [CLI](#cli)
- [Concurrency and workers](#concurrency-and-workers)
- [Reading order](#reading-order)
- [Diagnostics and warnings](#diagnostics-and-warnings)
- [Limitations and limits](#limitations-and-limits)
- [Development](#development)
- [License](#license)

## Installation

CPython **3.10–3.15**. Not yet on PyPI.

Install **0.5.0** with one command. pip also installs the OCR runtime and Korean/English data; default recognition works offline.

```bash
python -m pip install "git+https://github.com/Aminoragit/sailing_pdf.git@main"
```

Automatic installation supports Windows x64, Linux x86_64/aarch64 (glibc 2.27+), and macOS 15+ (Intel/Apple silicon), based on the OCR dependency's prebuilt wheels. Windows ARM64, 32-bit systems and older OS versions are outside this automatic-installation matrix. The `0.3.4` filenames and platform tags below describe previous releases.

### Release wheels

Download the wheel for your platform from the [GitHub releases](https://github.com/Aminoragit/sailing_pdf/releases) (SHA-256 on the release page) and install it. Wheels are not kept in the repository.

| Platform | Tag in the file name |
| --- | --- |
| Windows x64 | `win_amd64` |
| Linux x86_64 · aarch64 (glibc 2.17+) | `manylinux_…_x86_64` · `manylinux_…_aarch64` |
| macOS Apple silicon · Intel | `macosx_…_arm64` · `macosx_…_x86_64` |

From 0.3.3 on there is one wheel per platform (`cp310-abi3`), for CPython 3.10 and every later version (tested on 3.10–3.15); up to 0.3.2 there is one per Python version (`cp312-cp312` is for 3.12 only).

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
python -m pip install sailing_pdf-0.3.4-cp310-abi3-win_amd64.whl
```

### Only the wheel you need: `tools/install_wheel.py`

It reads the running Python's version, the OS and the CPU (and the glibc or macOS version) and downloads and installs **just the one** matching wheel. It uses only the standard library, so it runs on a bare Python, and it checks the download against the SHA-256 that GitHub reports. The repository is private: put a token that can read it in `GH_TOKEN` (the token is never printed and is not sent on to the storage host downloads redirect to). Run it with the Python that should get sailing_pdf (a venv's python, for example).

```bash
python tools/install_wheel.py                          # newest release: download and install the one matching wheel
python tools/install_wheel.py --version 0.3.4 --download-only --dest wheels-cache
python tools/install_wheel.py --source wheels-cache    # offline: pick the matching wheel from a folder
python tools/install_wheel.py --show                   # print what this Python needs (version, OS, CPU)
```

### From source

Download the repository and run `python -m pip install .` in its root.

### Engine

Current installations require `Pillow>=10.0` and `tesserocr==2.12.0`. pip installs the OCR wheel containing Tesseract and Leptonica; sailing_pdf ships Korean/English models. No separate executable installation or data download is required.

- Installations without the engine (source installs, other platforms) get `pypdfium2` (>=5.0,<6) as a dependency and use its PDFium as a fallback engine. Results are identical; only text-only extraction is slower.
- `sailing_pdf.engine_info()` (version, engine, and whether the bundled engine, the native core and the text-only parser are in use) and a result's `engine_version` name the engine in use; `SAILING_PDF_ENGINE=bundled|pypdfium2` chooses one.
- With a C compiler, installation also builds an optional native layout core (`sailing_pdf._native`); without one, identical pure-Python code runs (`SAILING_PDF_PURE_PYTHON=1` forces it).

Building the engine, its patch and wheels that bundle it: [pdfium/README.md](../pdfium/README.md).

## Export output

```python
result = sailing_pdf.extract("document.pdf", "output", workers=8)
```

```text
output/
  document.md          # reading-order text, tables, relative image links
  document.json        # pages, blocks, coordinates, table cells, diagnostics
  page-0001.png        # page previews (render_pages=False / --no-render to skip)
  image-<sha256>.jpg   # embedded JPEGs, byte for byte
  image-<sha256>.png   # other embedded images (extract_images=False / --no-images to skip)
```

- `output` must be new or empty (missing parent directories are created); existing files are never overwritten. Each image is stored once per document.
- Besides paths, `bytes` and binary streams are accepted: `sailing_pdf.open(data)`, `sailing_pdf.open(stream=data, filetype="pdf")`, `sailing_pdf.extract(data)`.
- `document_files=False` leaves out `document.json` and `document.md`, for callers that use the returned result and need only the image files (a service, say).
- The order of blocks does not depend on `dpi`; `dpi` changes only pixel boxes and page image sizes.
- `document.json` is written page by page, so the whole JSON is never built in memory (peak memory of writing it for a 940-page document: 69 MiB to 1 MiB, byte for byte the same output). Past its limit the write stops at once and the partial file is removed. `to_json()` returns one string and needs memory for all of it.

## API

| API | Behaviour |
| --- | --- |
| `open(source, *, password="", settings=None)` | read-only `Document` from a path, bytes or stream; use `with` |
| `doc.metadata`, `doc.get_toc()`, `doc.name` | document info, bookmarks, path (empty for in-memory input) |
| `page.get_text("text" / "markdown" / "dict" / "blocks" / "words")` | reading-order text and structure, without table duplicates |
| `page.find_tables(strict=False)` | `TableList` (a tuple of `Table` plus `warnings`): `rows` / `cells` / `content` / `markdown` / `bbox`. Empty without warnings means the page has no tables; with `strict=True` a page where some were not extracted raises `ValueError` with the first warning |
| `page.get_pixmap(dpi=96)` | `Pixmap`: `save()` / `tobytes(output)` / `to_pil()` / `close()` |
| `page.extract(dpi=96)` | `PageResult` |
| `extract(source, output_dir=None, *, dpi=96, workers=1, tables=True, ...)` | `DocumentResult`: `text` / `markdown` / `pages` / `to_dict()` / `to_json()` |
| `analyze_pdf(source, settings=None, password="")` | text layout only (`LayoutResult`) |

Methods called on one `Page` object share their glyph, line and table work. Results do not depend on the order of the calls, and calling `words`, `text`, `find_tables()` and `markdown` on every page takes 0.38x the time of 0.3.3 on the 9 documents.

A table's `rows` and Markdown show merged cells as a rectangular grid with empty positions (a merged cell's text in its first position); the spans are in `Table.cells` and the `row_span` / `column_span` of JSON `blocks[].cells`.

```python
for table in page.find_tables():
    for cell in table.cells:
        print(cell.row, cell.column, cell.row_span, cell.column_span, cell.text)
```

### PyMuPDF mapping

| PyMuPDF | sailing_pdf | Notes |
| --- | --- | --- |
| `fitz.open(path)` / `fitz.open(stream=data, filetype="pdf")` | `sailing_pdf.open(path)` / `sailing_pdf.open(stream=data, filetype="pdf")` | read-only |
| `len(doc)`, `doc.page_count`, `doc[i]`, `doc.load_page(i)` | same | negative indices |
| `doc.metadata`, `doc.get_toc()` | same | same key names (no `format`/`encryption`/`trapped`); TOC as `[level, title, page]` |
| `page.get_text()` | same | **sorted into reading order**; table areas as table text |
| `page.get_text("blocks")`, `page.get_text("words")` | same tuple layout | points from the visible page's top-left |
| `page.get_text("dict")` | `page.get_text("dict")` | **different schema** (`PageResult`) |
| `page.find_tables().tables[i].extract()` | `page.find_tables()[i].rows` | plus `Table.cells` (merged cells), `Table.markdown`, `Table.bbox` |
| `page.get_pixmap(dpi=...)`, `pix.save()`, `pix.tobytes("png")` | same | `save()` never overwrites |
| `page.rect`, `page.rotation` | same | `rect` is `Box(x0, y0, x1, y1)` |
| scan OCR | built-in Korean/English local OCR | [OCR/THR/isolation guide](ocr-and-isolation.md) |
| editing, annotations, forms, signatures, other formats | not supported | |

### Coordinates and numbering

- `Page.number` is zero-based; `PageResult.number` is one-based.
- JSON `schema_version` is `1` (0.3.4 adds `cells` to table blocks).
- `blocks[].bbox` `{x, y, w, h}` are **pixels at the chosen DPI from the visible page's top-left**.
- `blocks[].rect`, `page.rect`, `Table.bbox`, `TableCell.bbox`, `get_text("words"/"blocks")`, `LayoutResult` and `diagnostics.split_x` are **points from the visible page's top-left** (`pixel = point × dpi / 72`).
- CropBox, `/Rotate` and Form XObject transforms are applied.

## CLI

```bash
sailing-pdf document.pdf                         # Markdown on stdout
sailing-pdf document.pdf --format text           # plain text
sailing-pdf document.pdf --format json           # structured JSON
sailing-pdf document.pdf -o output --dpi 144     # Markdown + JSON + PNG/images
sailing-pdf big.pdf -o output --workers 8        # several processes
sailing-pdf big.pdf --format text --no-tables --workers 8   # fastest plain text
sailing-pdf protected.pdf --ask-password
```

- For automation, `--password-stdin` reads one UTF-8 password line; passwords are never command-line arguments.
- Exit codes: `0` success, `1` extraction failure, `2` invalid usage.
- On failure stderr carries only `{"ok": false, "error": {"code": "..."}}`, without document text, passwords or paths. A successful export prints `{"ok": true, "pages": N}`.

## Concurrency and workers

- PDFium is not thread-safe, even across documents. sailing_pdf serializes every PDFium call with a process-wide lock, so thread pools (FastAPI and similar) cannot crash it, but threads do not add speed. For throughput use `workers=N`.
- Workers start as plain Python subprocesses, not multiprocessing, so no `if __name__ == "__main__":` guard is needed; small documents run sequentially to avoid the start-up cost.
- Direct pypdfium2 calls in the same process are outside this lock.
- With `workers` of 2 or more, `Settings(worker_timeout=seconds)` bounds the worker processes (no limit by default): past it they are stopped, the files of the call are removed, including those the workers already wrote, and `TimeoutError("worker_timeout")` is raised. An interrupt (Ctrl+C) cleans up the same way.
- The workers' results together may not exceed `max_json_bytes`; past it the workers are stopped and `output_limit_exceeded` is raised. Results travel at about half their JSON size, so any result within the JSON limit passes.
- Worker results are read back as sailing_pdf result types only, so a subverted parser in a worker cannot run code in the calling process.

## Reading order

- Rows, lines and paragraphs come from per-glyph PDFium coordinates. Two columns are detected from repeated lines on both sides of a gutter. Full-width headings and rows split the page into bands, each read **left column top to bottom, right column top to bottom, then the full-width row**. Paragraphs break at vertical gaps, numbered headings and changes of type size (headings, captions, footnotes).
- Each page is classified independently; a later form or table page cannot change an earlier paper page.
- `/Rotate` pages are handled the same way when their text reads left to right on screen. Pages dominated by vertical, sideways or right-to-left text keep PDFium's content order.
- Rotated glyphs on a horizontal page (arXiv margin stamps, vertical axis titles, vertical diagram labels) stay out of horizontal lines and follow the page's text as whole paragraphs; inside a table cell they belong to that cell. Glyphs turned one by one on a level baseline, such as some producers' italics, stay in the text.
- Pages with three or more prose columns (IRS instructions, statistical reports) are `multi_column`: each band under a full-width heading is read column by column, left to right. Pages of short aligned cells (tables) keep row order.
- Filled form fields and text annotations read in place ("Applicant name: Jane Q Example"). PDFium flattens annotations in a second open copy of the file, and the flattened page is used only if every character of the original survives. The file never changes.
- Ruled tables come from PDFium vector paths; borderless tables only from short cells aligned in at least three rows and three columns. On pages with ruled cells, borderless tables are looked for in the bands above, below and between them, and a candidate that a vertical rule runs through (the boxes of a diagram) or whose grid is less than 40% filled (scattered labels, prose broken into short runs) is not a table. Table areas are removed from prose; tables and images are inserted without breaking column order. Slide frames and one-cell boxes are not tables.

## Diagnostics and warnings

Diagnostic `kind`: `two_column`, `single_column`, `blank`, `multi_column`, `unsupported_layout`, `unsupported_rotation`, `unsupported_text_direction`, `unreadable`.

Warnings: `no_text_layer`, `low_column_confidence`, `more_than_two_columns`, `rotation_not_supported`, `text_direction_not_supported`, `rotated_tables_not_extracted`, `text_direction_tables_not_extracted`, `partially_clipped_table_not_extracted`, `table_detection_failed`, `vector_graphics_too_complex_for_tables`, `text_too_complex_for_tables`, `table_only_page`, `page_load_failed`, `page_not_rendered`, `image_skipped_pixel_limit`, `image_extraction_failed`.

## Limitations and limits

- Damaged files PDFium cannot open fail with `pdf_open_failed`: 8 of the 678 files in the pdf.js regression corpus. PyMuPDF recovers content from one of them (Brotli-compressed streams, a new PDF 2.0 filter).
- Built-in Korean/English OCR and THR handle scans without a usable text layer, including mixed native/scan pages. pip includes the runtime and language data; recognition never downloads models ([configuration](ocr-and-isolation.md)).
- Regional column changes, overlapping OCR boxes, panels and number fragments are handled; ambiguous free-form layouts and poor scans still require review.
- The first table row becomes the Markdown header. A really empty cell is a cell with text ""; a position no cell covers (the free corner of an L-shaped table) has no cell. Cells overlap where the drawn rules do. Tables cut by the CropBox are skipped with a warning.
- JPEGs with an SMask are exported byte for byte, without transparency (as PyMuPDF's `extract_image()` does).

### Default limits

| Item | Default |
| --- | --- |
| PDF size · pages | 1 GiB · 10,000 pages |
| Characters per page | 400,000 |
| Page PNG · decoded image | 40 million pixels each |
| Export total | 10 billion pixels · 100,000 images |
| Text + Markdown total | 64 million characters |
| JSON | 256 MiB |
| DPI | 36–300 |

- Exceeding a document-wide limit fails instead of truncating. A problem with one page or one image (it cannot be loaded, exceeds the render or decode budget, or has no renderable area) skips only that item, with a page warning.
- Table detection is limited per page to 250,000 path segments, 100,000 rule crossings and 4 million steps per stage (crossing tests, cell search, glyph assignment). Past a limit the page gets no ruled tables and the warning `vector_graphics_too_complex_for_tables` (`text_too_complex_for_tables` for borderless tables); its text stays in the running text. This keeps a dense grid of a few kilobytes from taking tens of seconds and gigabytes; the limits are at least 8 times what real documents need.

```python
settings = sailing_pdf.Settings(max_pages=100, max_pdf_bytes=50 * 1024 * 1024)
result = sailing_pdf.extract("document.pdf", settings=settings)
```

Use `extract(..., isolated=True)` / `extract_isolated()` for untrusted PDFs. Even opening happens in the child, with a default 60 s deadline, 512 MiB budget and process-tree cleanup. This is not an OS permission sandbox ([details](ocr-and-isolation.md)).

## Development

```bash
python -m pip install -e ".[test]"
python setup.py build_ext --inplace   # optional: native core (and the engine binary, when present)
python -m pytest
SAILING_PDF_ENGINE=pypdfium2 python -m pytest   # the fallback engine
python benchmarks/reading_order.py
python benchmarks/tables.py                  # table detection, structure and cells (--labels folder: your own)
python benchmarks/conservation.py your.pdf   # no lost or repeated text
python tools/vendor_pdfium.py   # regenerate the engine bindings (from pypdfium2 5.14.0)
```

- Tests use synthetic PDFs only. The Korean-text test finds Malgun Gothic on Windows; elsewhere set `SAILING_PDF_TEST_FONT` (the test is skipped otherwise).
- `tests/test_native.py` checks that the native core and pure Python give identical results.
- Run tests locally using the commands above. GitHub Actions runs manually only, with no push, PR or scheduled triggers. Start `release.yml` when platform engines/wheels are needed; manually selecting a `v*` tag attaches them to a release.

## License

**sailing_pdf's own code is released under the Apache License 2.0** (Copyright 2026 Aminoragit). See [LICENSE](../LICENSE), provenance in [NOTICE](../NOTICE) and third-party components in [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md). This is not legal advice; check the duties for your form of redistribution.

**The license of project-owned code may change in future releases.** Any change will be stated for that release and does not retroactively revoke rights granted for versions already released under Apache-2.0. It is limited to code the copyright holders have the right to relicense. Contributions and third-party dependencies keep their own rights and licenses.

| Component | Role | License |
| --- | --- | --- |
| sailing_pdf (including internal paper_columnfix and tables) | API, layout, table detection | Apache-2.0 |
| sailing engine: [PDFium](https://pdfium.googlesource.com/pdfium/) + [text-extraction patch](../pdfium/README.md) | bundled PDF engine (`sailing_pdf/_pdfium`, release wheels) | BSD-3-Clause plus the third-party terms of its build (`sailing_pdf/_pdfium/licenses/pdfium`) |
| engine bindings and helpers (taken from [pypdfium2](https://github.com/pypdfium2-team/pypdfium2), package names changed) | `sailing_pdf/_pdfium` | Apache-2.0 OR BSD-3-Clause (`sailing_pdf/_pdfium/licenses/pypdfium2`) |
| [pypdfium2](https://github.com/pypdfium2-team/pypdfium2) | fallback engine where none is bundled | Apache-2.0 OR BSD-3-Clause |
| [Pillow](https://github.com/python-pillow/Pillow) | image buffers and encoding | MIT-CMU (HPND family) |

Table detection re-implements the method documented by pdfplumber (MIT) on PDFium; pdfplumber is not a dependency (notice in THIRD_PARTY_NOTICES.md). When redistributing binaries, wheels, executables or containers, keep LICENSE/NOTICE and the engine notices in `sailing_pdf/_pdfium/licenses`. [pypdfium2 licensing](https://github.com/pypdfium2-team/pypdfium2#licensing)
