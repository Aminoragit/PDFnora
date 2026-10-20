# sailing_pdf

[한국어 (default)](README.md) · **English** · [简体中文](README.zh-CN.md) · [日本語](README.ja.md)

sailing_pdf is a fast, local library that extracts text, tables and images from PDFs **in reading order**. It fixes reading order page by page on two-column papers and rotated pages, rebuilds ruled tables cell by cell, and renders pages. It ships with **its own PDF engine** (the sailing engine, a PDFium build tuned for text extraction) and a C layout core; its code is Apache-2.0.

- **Fast**: on 9 real documents in total, text-only extraction takes **0.56x** PyMuPDF `get_text()`'s time (about 1.8x faster), extraction with tables is **10.7x** faster than PyMuPDF's `get_text()` + `find_tables()` (23x with `workers=8`), and exporting page PNGs and images **3.7x** (10.5x). [Performance](#performance)
- **Reading order from geometry**: columns are detected from glyph positions, not content-stream order. On synthetic pages drawn in shuffled order it scores 1.00 (PyMuPDF 0.23, `sort=True` 0.55). Two columns, three or more prose columns, `/Rotate` pages and filled form values all read in place. [Accuracy](#accuracy)
- **Robust**: no crashes or hangs on the 678-file pdf.js regression corpus. Damaged xref tables are handled the way PDFium repairs them; an unloadable page or one huge image is skipped with a warning; calls from threads cannot crash the process (PDFium calls are serialized); document-wide limits fail instead of truncating; a failed export removes only the files it created.
- **Permissive license**: Apache-2.0. The bundled engine (PDFium) and its bindings are BSD-3-Clause and Apache-2.0 licensed and ship with their notices. Unlike PyMuPDF (AGPL-3.0 or a commercial license) it can go into commercial products as is. This is not legal advice; see [License](#license) for redistribution duties.
- **Local only**: no network, external API or LLM calls; error messages never contain document text, paths or passwords.

Familiar `open()` / `get_text()` / `get_pixmap()` calls are provided, but this is **not a complete PyMuPDF replacement** (no editing, annotations or OCR). See [Migrating from PyMuPDF](#migrating-from-pymupdf).

## Installation

Python **3.10+**. Not yet on PyPI.

**Release wheels (recommended)**: download the wheel for your platform from the [GitHub releases](https://github.com/Aminoragit/sailing_pdf/releases) (SHA-256 on the release page) and install it. Pick it by file name: Windows x64 is `win_amd64`, Linux x86_64 `manylinux_…_x86_64`, Apple silicon Macs `macosx_…_arm64`. From 0.3.3 on there is one wheel per platform (`cp310-abi3`), for CPython 3.10 and every later version; up to 0.3.2 there is one per Python version (`cp312-cp312` is for 3.12 only). Wheels are not kept in the repository.

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
python -m pip install sailing_pdf-0.3.4-cp310-abi3-win_amd64.whl
```

**Only the wheel you need**: `tools/install_wheel.py` reads the running Python's version, the OS and the CPU (and the glibc or macOS version) and downloads and installs **just the one** matching wheel. It uses only the standard library, so it runs on a bare Python, and it checks the download against the SHA-256 that GitHub reports. The repository is private: put a token that can read it in `GH_TOKEN` (the token is never printed and is not sent on to the storage host downloads redirect to). Run it with the Python that should get sailing_pdf (a venv's python, for example).

```bash
python tools/install_wheel.py                          # newest release: download and install the one matching wheel
python tools/install_wheel.py --version 0.3.4 --download-only --dest wheels-cache
python tools/install_wheel.py --source wheels-cache    # offline: pick the matching wheel from a folder
python tools/install_wheel.py --show                   # print what this Python needs (version, OS, CPU)
```

Older commits contain the 0.3.1 wheels (about 112 MB). To clone without downloading files from history, use `git clone --filter=blob:none https://github.com/Aminoragit/sailing_pdf.git`.

**From source**: download the repository and run `python -m pip install .` in its root (see the engine note below).

**Engine**: the release wheels (Windows x64, Linux x86_64 and aarch64 with glibc 2.17+, macOS arm64 and x86_64; CPython 3.10 and later, tested on 3.10–3.15) contain the sailing engine and the native core, and depend on `Pillow>=10.0` alone. Installations without the engine (source installs, other platforms) get `pypdfium2` (>=5.0,<6) as a dependency and use its PDFium as a fallback engine: results are identical, only text-only extraction is slower. `sailing_pdf.engine_info()` (version, engine, and whether the bundled engine, the native core and the text-only parser are in use) and a result's `engine_version` name the engine in use; `SAILING_PDF_ENGINE=bundled|pypdfium2` chooses one. With a C compiler, installation also builds an optional native layout core (`sailing_pdf._native`); without one, identical pure-Python code runs (`SAILING_PDF_PURE_PYTHON=1` forces it).

## Quick start

```python
import sailing_pdf

with sailing_pdf.open("document.pdf") as doc:
    print(doc.page_count, doc.metadata.get("title"))
    page = doc[0]                      # zero-based
    print(page.get_text())             # text in reading order
    print(page.get_text("markdown"))   # tables as Markdown tables
    words = page.get_text("words")     # (x0, y0, x1, y1, word, block, line, word_no)
    tables = page.find_tables()        # tables.warnings says why some were not extracted
    for table in tables:
        print(table.rows)              # a merged cell's text in its first position, "" where it spans
        for cell in table.cells:       # merged cells carry row_span and column_span
            print(cell.row, cell.column, cell.row_span, cell.column_span, cell.text)
    with page.get_pixmap(dpi=144) as pixmap:
        pixmap.save("page.png")        # format from the extension; never overwrites
```

Extract a whole document in memory, or export it to a directory:

```python
result = sailing_pdf.extract("document.pdf")              # text and tables, no files
print(result.markdown)

result = sailing_pdf.extract("document.pdf", "output", workers=8)   # large documents in parallel
```

```text
output/
  document.md          # reading-order text, tables, relative image links
  document.json        # pages, blocks, coordinates, table cells, diagnostics
  page-0001.png        # page previews (render_pages=False / --no-render to skip)
  image-<sha256>.jpg   # embedded JPEGs, byte for byte
  image-<sha256>.png   # other embedded images (extract_images=False / --no-images to skip)
```

`output` must be new or empty (missing parent directories are created); existing files are never overwritten. Each image is stored once per document. Besides paths, `bytes` and binary streams are accepted: `sailing_pdf.open(data)`, `sailing_pdf.open(stream=data, filetype="pdf")`, `sailing_pdf.extract(data)`.

`document_files=False` leaves out `document.json` and `document.md`, for callers that use the returned result and need only the image files (a service, say). The order of blocks does not depend on `dpi`; `dpi` changes only pixel boxes and page image sizes.

## Migrating from PyMuPDF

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
| editing, annotations, forms, signatures, OCR, other formats | not supported | |

## Performance

Seconds on 9 distinct real public-sector documents (private, 9–940 pages). Windows 11, Python 3.15, 16 logical cores, sailing engine (based on PDFium 156.0.8076.0), PyMuPDF 1.28.2. The PC was shared with other work, so numbers are noisy; both engines ran back to back per document, imports excluded.

- **+Tables**: PyMuPDF `get_text("blocks")` + `find_tables()` / sailing_pdf `extract()` (wall time)
- **Export**: the above plus 96 DPI page PNGs and embedded images written to disk / sailing_pdf `extract(output_dir)`
- **×8**: `workers=8`

| Document | +Tables PyMuPDF | +Tables sailing | +Tables sailing ×8 | Export PyMuPDF | Export sailing | Export sailing ×8 |
|---|---:|---:|---:|---:|---:|---:|
| 940 pp., all `/Rotate` | 34.98 | 3.00 | **1.08** | 92.79 | 47.07 | **14.36** |
| 651 pp., dotted rules | 100.13 | 7.96 | **2.40** | 122.42 | 16.57 | **5.08** |
| 213 pp. | 4.23 | **0.59** | 0.60 | 8.15 | 1.66 | **1.06** |
| 87 pp., two columns, tables | 40.87 | 3.56 | **1.30** | 42.91 | 5.65 | **1.68** |
| 29 pp., vector-heavy | 9.83 | 1.89 | **1.82** | 11.48 | 3.14 | **1.31** |
| 22 pp., HWP | 6.34 | 0.97 | **0.94** | 7.11 | 1.65 | **0.88** |
| 19 pp. | 0.40 | 0.15 | **0.13** | 1.62 | **1.00** | 1.33 |
| 17 pp., slides | 0.51 | **0.20** | 0.22 | 1.54 | 1.52 | **1.03** |
| 9 pp. | 0.18 | 0.10 | **0.05** | 0.80 | **0.77** | 0.78 |
| **Total** | **197.5** | **18.4** | **8.5** | **288.8** | **79.0** | **27.5** |

- In total, extraction with tables is **10.7x** faster (**23.1x** with `workers=8`) and export **3.7x** (**10.5x**). The more vector rules, the larger the gap; most export time is PNG encoding.
- The 29-page document that exceeded a 120 s limit now takes 1.9 s with tables and 3.1 s to export (1.3 s with `workers=8`), against 9.8 s / 11.5 s for PyMuPDF.

### Text only

CPU seconds for PyMuPDF `get_text()` and sailing_pdf `analyze_pdf()` (reading-order analysis included) in one process with one worker; each document ran 5 times in fresh processes, alternating engines, and the fastest run is shown.

| Document | PyMuPDF | pure Python (pypdfium2 engine) | native core (pypdfium2 engine) | **sailing_pdf (bundled engine)** |
|---|---:|---:|---:|---:|
| 940 pp., all `/Rotate` | 1.03 | 4.34 | 1.78 | **0.86** |
| 651 pp., dotted rules | 2.83 | 6.34 | 3.50 | **1.30** |
| 213 pp. | 0.27 | 0.69 | 0.39 | **0.14** |
| 87 pp., two columns, tables | 0.33 | 0.78 | 0.42 | **0.23** |
| 29 pp., vector-heavy | 0.30 | 0.47 | 0.33 | **0.12** |
| 22 pp., HWP | 0.17 | 0.23 | 0.19 | **0.08** |
| 19 pp. | 0.06 | 0.09 | 0.06 | **0.03** |
| 17 pp., slides | 0.06 | 0.08 | 0.05 | **0.02** |
| 9 pp. | **0.02** | 0.03 | **0.02** | **0.02** |
| **Total** | **5.06** | **13.06** | **6.73** | **2.80** |

- **sailing_pdf (bundled engine)**: **0.55x** in total (median over runs 0.56x), and each of the 9 documents is **as fast as PyMuPDF or faster**. The 940-page document takes 0.86 s against 1.03 s, the 651-page one 1.30 s against 2.83 s. For calls that need text alone, the bundled engine parses text only and skips paths, colors and image data ([pdfium/](pdfium/README.md)).
- **pypdfium2 engine** (installations without the bundled engine): 1.3x PyMuPDF's time with the native core and 2.6x with pure Python (`SAILING_PDF_PURE_PYTHON=1` or no compiler), with results byte-identical to the bundled engine's.
- Comparing the engines alone (loading pages and building text pages, C++), stock PDFium takes 1.14x PyMuPDF's whole time and the bundled engine 0.40x (in-memory input, medians). On small documents the difference is about 0.1 s.

Reproduce with `python benchmarks/speed.py file.pdf --workers 8` (measures PyMuPDF too when installed; prints timings only).

## Accuracy

- **Reading order**: `python benchmarks/reading_order.py` builds synthetic pages with known order (two columns, full-width headings, narrow gutters, three columns, one column) and draws them twice. Drawn column by column, PyMuPDF `get_text()` scores 0.997 and sailing_pdf 1.000; drawn in shuffled order, PyMuPDF `get_text()` scores 0.230, `get_text(sort=True)` 0.549 and sailing_pdf 1.000 (LCS ratio). Synthetic pages do not guarantee accuracy on every real document.
- **Tables**: on 9 distinct real documents (1,987 pages), sailing_pdf finds 458 of the 461 tables pdfplumber 0.11.9 finds in the same area (IoU 0.9 or more), 456 of them with the same grid, and 98.9% identical cell text. By the same measure PyMuPDF `find_tables()` reaches 383, 335 and 93.4%, and reports 553 tables pdfplumber does not (sailing_pdf: 2). Most remaining differences are overlapping cells, where pdfplumber repeats the same characters in several cells and sailing_pdf puts them in one, and private-use-area symbol glyphs that sailing_pdf drops.
- **Table structure**: `python benchmarks/tables.py` scores detection (precision and recall), structure (the exact grid, merged cells included) and cells (position, span and text) separately, on synthetic tables with known answers (a ruled grid, merged and empty cells, a two-level header, a borderless table, ruled and borderless tables on one page) and on pages that hold none (two-column prose, a diagram or scattered labels beside a ruled table). 0.3.4 scores 1.0 on all 8 tables; by the same measure 0.3.3 reaches recall 0.875, structure 0.5 and cells 0.72. A missed table counts as a failure, never left out of an average. Labelled documents of your own are scored per document family and split (development/test) with `--labels folder` (format in the script). Synthetic pages do not guarantee accuracy on real documents.
- **Glyph conservation**: across 18 documents (the corpus above plus 9 public ones: arXiv papers, IRS form and instructions, a US Census report, Apple's 10-K and more), all 2,343 pages that go through layout analysis satisfy "PDFium glyphs = text + table cells" with tables included: no losses, no duplicates. The other pages keep PDFium's content order because of their text direction. Private-use icon glyphs are dropped on purpose. Check your own files with `python benchmarks/conservation.py file.pdf`.
- **Robustness**: on the mozilla/pdf.js test corpus (678 files under 2 MB: damaged xref tables, Type3 fonts, rotation, Arabic, forms, annotations...) there are no crashes or hangs, and 665 files succeed, the same as raw PDFium. Every file with text yields at least 90% of PDFium's raw text, and the 58 files with forms or annotations read 3,202 more characters.

Raw character counts against PyMuPDF can mislead: for a HWP title drawn 19 times with tiny offsets as a shadow effect, PyMuPDF extracts it 19 times while PDFium extracts the visible copy once.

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

For automation, `--password-stdin` reads one UTF-8 password line; passwords are never command-line arguments. Exit codes: `0` success, `1` extraction failure, `2` invalid usage. On failure stderr carries only `{"ok": false, "error": {"code": "..."}}`, without document text, passwords or paths. A successful export prints `{"ok": true, "pages": N}`.

## API and coordinates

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

`Page.number` is zero-based; `PageResult.number` is one-based. JSON `schema_version` is `1` (0.3.4 adds `cells` to table blocks). `blocks[].bbox` `{x, y, w, h}` are **pixels at the chosen DPI from the visible page's top-left**; `blocks[].rect`, `page.rect`, `Table.bbox`, `TableCell.bbox`, `get_text("words"/"blocks")`, `LayoutResult` and `diagnostics.split_x` are **points from the visible page's top-left** (`pixel = point × dpi / 72`). CropBox, `/Rotate` and Form XObject transforms are applied.

**Concurrency**: PDFium is not thread-safe, even across documents. sailing_pdf serializes every PDFium call with a process-wide lock, so thread pools (FastAPI and similar) cannot crash it, but threads do not add speed. For throughput use `workers=N`. Workers start as plain Python subprocesses, not multiprocessing, so no `if __name__ == "__main__":` guard is needed; small documents run sequentially to avoid the start-up cost. Direct pypdfium2 calls in the same process are outside this lock.

## Reading order and diagnostics

- Rows, lines and paragraphs come from per-glyph PDFium coordinates. Two columns are detected from repeated lines on both sides of a gutter. Full-width headings and rows split the page into bands, each read **left column top to bottom, right column top to bottom, then the full-width row**. Paragraphs break at vertical gaps, numbered headings and changes of type size (headings, captions, footnotes).
- Each page is classified independently; a later form or table page cannot change an earlier paper page.
- `/Rotate` pages are handled the same way when their text reads left to right on screen. Pages dominated by vertical, sideways or right-to-left text keep PDFium's content order.
- Rotated glyphs on a horizontal page (arXiv margin stamps, vertical axis titles, vertical diagram labels) stay out of horizontal lines and follow the page's text as whole paragraphs; inside a table cell they belong to that cell. Glyphs turned one by one on a level baseline, such as some producers' italics, stay in the text.
- Pages with three or more prose columns (IRS instructions, statistical reports) are `multi_column`: each band under a full-width heading is read column by column, left to right. Pages of short aligned cells (tables) keep row order.
- Filled form fields and text annotations read in place ("Applicant name: Jane Q Example"). PDFium flattens annotations in a second open copy of the file, and the flattened page is used only if every character of the original survives. The file never changes.
- Ruled tables come from PDFium vector paths; borderless tables only from short cells aligned in at least three rows and three columns. On pages with ruled cells, borderless tables are looked for in the bands above, below and between them, and a candidate that a vertical rule runs through (the boxes of a diagram) or whose grid is less than 40% filled (scattered labels, prose broken into short runs) is not a table. Table areas are removed from prose; tables and images are inserted without breaking column order. Slide frames and one-cell boxes are not tables.

Diagnostic `kind`: `two_column`, `single_column`, `blank`, `multi_column`, `unsupported_layout`, `unsupported_rotation`, `unsupported_text_direction`, `unreadable`.
Warnings: `no_text_layer`, `low_column_confidence`, `more_than_two_columns`, `rotation_not_supported`, `text_direction_not_supported`, `rotated_tables_not_extracted`, `text_direction_tables_not_extracted`, `partially_clipped_table_not_extracted`, `table_detection_failed`, `vector_graphics_too_complex_for_tables`, `text_too_complex_for_tables`, `table_only_page`, `page_load_failed`, `page_not_rendered`, `image_skipped_pixel_limit`, `image_extraction_failed`.

## Limitations and limits

- Damaged files PDFium cannot open fail with `pdf_open_failed`: 8 of the 678 files in the pdf.js regression corpus. PyMuPDF recovers content from one of them (Brotli-compressed streams, a new PDF 2.0 filter).
- **No OCR.** Scanned pages without a text layer render, but return no text and `no_text_layer`.
- Multi-column pages mixed with chart labels, overlapping text, irregular magazine layouts and complex figures or tables across columns have no guaranteed reading order.
- The first table row becomes the Markdown header. `rows` and Markdown show merged cells as a rectangular grid with empty positions; the spans are in `Table.cells` and JSON `blocks[].cells` (`row_span`, `column_span`). A really empty cell is a cell with text ""; a position no cell covers (the free corner of an L-shaped table) has no cell. Cells overlap where the drawn rules do. Tables cut by the CropBox are skipped with a warning.
- JPEGs with an SMask are exported byte for byte, without transparency (as PyMuPDF's `extract_image()` does).
- Defaults: 1 GiB PDF, 10,000 pages, 400,000 characters per page, 40 million pixels per page PNG or decoded image, 10 billion exported pixels and 100,000 images in total, 64 million text+Markdown characters, 256 MiB JSON, DPI 36–300. Exceeding a document-wide limit fails instead of truncating. A problem with one page or one image (it cannot be loaded, exceeds the render or decode budget, or has no renderable area) skips only that item, with a page warning.
- Table detection is limited per page to 250,000 path segments, 100,000 rule crossings and 4 million steps per stage (crossing tests, cell search, glyph assignment). Past a limit the page gets no ruled tables and the warning `vector_graphics_too_complex_for_tables` (`text_too_complex_for_tables` for borderless tables); its text stays in the running text. This keeps a dense grid of a few kilobytes from taking tens of seconds and gigabytes; the limits are at least 8 times what real documents need.

```python
settings = sailing_pdf.Settings(max_pages=100, max_pdf_bytes=50 * 1024 * 1024)
result = sailing_pdf.extract("document.pdf", settings=settings)
```

With `workers` of 2 or more, `Settings(worker_timeout=seconds)` bounds the worker processes (no limit by default): past it they are stopped, the files of the call are removed, including those the workers already wrote, and `TimeoutError("worker_timeout")` is raised. An interrupt (Ctrl+C) cleans up the same way. The workers' results together may not exceed `max_json_bytes`; past it the workers are stopped and `output_limit_exceeded` is raised. Results travel at about half their JSON size, so any result within the JSON limit passes. Worker results are read back as sailing_pdf result types only, so a subverted parser in a worker cannot run code in the calling process.

`document.json` is written page by page, so the whole JSON is never built in memory (peak memory of writing it for a 940-page document: 69 MiB to 1 MiB, byte for byte the same output). Past its limit the write stops at once and the partial file is removed. `to_json()` returns one string and needs memory for all of it.

Limits are not a time limit within one process or a parser sandbox. Servers processing untrusted PDFs should add process isolation and timeouts.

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

Tests use synthetic PDFs only. The Korean-text test finds Malgun Gothic on Windows; elsewhere set `SAILING_PDF_TEST_FONT` (the test is skipped otherwise). `tests/test_native.py` checks that the native core and pure Python give identical results. See [CHANGELOG.md](CHANGELOG.md). Building the engine, its patch and wheels that bundle it: [pdfium/README.md](pdfium/README.md). `.github/workflows/release.yml` builds and tests the engine and wheels for every platform, and attaches them to a release when a `v*` tag is pushed.

## License

**sailing_pdf's own code is released under the Apache License 2.0** (Copyright 2026 Aminoragit). See [LICENSE](LICENSE), provenance in [NOTICE](NOTICE) and third-party components in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

**The license of project-owned code may change in future releases.** Any change will be stated for that release and does not retroactively revoke rights granted for versions already released under Apache-2.0. It is limited to code the copyright holders have the right to relicense. Contributions and third-party dependencies keep their own rights and licenses.

| Component | Role | License |
| --- | --- | --- |
| sailing_pdf (including internal paper_columnfix and tables) | API, layout, table detection | Apache-2.0 |
| sailing engine: [PDFium](https://pdfium.googlesource.com/pdfium/) + [text-extraction patch](pdfium/README.md) | bundled PDF engine (`sailing_pdf/_pdfium`, release wheels) | BSD-3-Clause plus the third-party terms of its build (`sailing_pdf/_pdfium/licenses/pdfium`) |
| engine bindings and helpers (taken from [pypdfium2](https://github.com/pypdfium2-team/pypdfium2), package names changed) | `sailing_pdf/_pdfium` | Apache-2.0 OR BSD-3-Clause (`sailing_pdf/_pdfium/licenses/pypdfium2`) |
| [pypdfium2](https://github.com/pypdfium2-team/pypdfium2) | fallback engine where none is bundled | Apache-2.0 OR BSD-3-Clause |
| [Pillow](https://github.com/python-pillow/Pillow) | image buffers and encoding | MIT-CMU (HPND family) |

Table detection re-implements the method documented by pdfplumber (MIT) on PDFium; pdfplumber is not a dependency (notice in THIRD_PARTY_NOTICES.md). When redistributing binaries, wheels, executables or containers, keep LICENSE/NOTICE and the engine notices in `sailing_pdf/_pdfium/licenses`. [pypdfium2 licensing](https://github.com/pypdfium2-team/pypdfium2#licensing)
