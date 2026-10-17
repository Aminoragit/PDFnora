# sailing_pdf

[한국어 (default)](README.md) · **English** · [简体中文](README.zh-CN.md) · [日本語](README.ja.md)

A fast, local PDF extraction library built on PDFium. It extracts text, tables and images, renders pages, and **fixes reading order page by page** on two-column papers and rotated pages. The only runtime dependencies are `pypdfium2` and `Pillow`; the project's own code is Apache-2.0.

- **Fast**: on 9 real documents in total, text-plus-table extraction is 7.1x faster than PyMuPDF's `get_text()` + `find_tables()` (20x with `workers=8`), and exporting page PNGs and images 3.6x (13x). Text-only extraction runs at 1.3x PyMuPDF's time with the native core, and beats PyMuPDF (0.56x) with the patched PDFium in [pdfium/](pdfium/README.md). [Performance](#performance)
- **Reading order from geometry**: columns are detected from glyph positions, not content-stream order. On synthetic pages drawn in shuffled order it scores 1.00 (PyMuPDF 0.23, `sort=True` 0.55). Two columns, three or more prose columns, `/Rotate` pages and filled form values all read in place. [Accuracy](#accuracy)
- **Robust**: no crashes or hangs on the 678-file pdf.js regression corpus. Damaged xref tables are handled the way PDFium repairs them; an unloadable page or one huge image is skipped with a warning; calls from threads cannot crash the process (PDFium calls are serialized); document-wide limits fail instead of truncating; a failed export removes only the files it created.
- **Permissive license**: Apache-2.0, unlike PyMuPDF (AGPL-3.0 or a commercial license), with Apache/BSD/MIT-CMU dependencies. This is not legal advice; see [License](#license) for redistribution duties.
- **Local only**: no network, external API or LLM calls; error messages never contain document text, paths or passwords.

Familiar `open()` / `get_text()` / `get_pixmap()` calls are provided, but this is **not a complete PyMuPDF replacement** (no editing, annotations or OCR). See [Migrating from PyMuPDF](#migrating-from-pymupdf).

## Installation

Python **3.10+**. Not yet on PyPI: download the repository and install from its root.

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
python -m pip install .
```

Dependencies: `pypdfium2>=5.0,<6` and `Pillow>=10.0`. pypdfium2 wheels ship the PDFium binary for common OS/Python combinations. With a C compiler, installation also builds an optional native layout core (`sailing_pdf._native`); without one, identical pure-Python code runs (`SAILING_PDF_PURE_PYTHON=1` forces it).

## Quick start

```python
import sailing_pdf

with sailing_pdf.open("document.pdf") as doc:
    print(doc.page_count, doc.metadata.get("title"))
    page = doc[0]                      # zero-based
    print(page.get_text())             # text in reading order
    print(page.get_text("markdown"))   # tables as Markdown tables
    words = page.get_text("words")     # (x0, y0, x1, y1, word, block, line, word_no)
    for table in page.find_tables():
        print(table.rows)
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

## Migrating from PyMuPDF

| PyMuPDF | sailing_pdf | Notes |
| --- | --- | --- |
| `fitz.open(path)` / `fitz.open(stream=data, filetype="pdf")` | `sailing_pdf.open(path)` / `sailing_pdf.open(stream=data, filetype="pdf")` | read-only |
| `len(doc)`, `doc.page_count`, `doc[i]`, `doc.load_page(i)` | same | negative indices |
| `doc.metadata`, `doc.get_toc()` | same | same key names (no `format`/`encryption`/`trapped`); TOC as `[level, title, page]` |
| `page.get_text()` | same | **sorted into reading order**; table areas as table text |
| `page.get_text("blocks")`, `page.get_text("words")` | same tuple layout | points from the visible page's top-left |
| `page.get_text("dict")` | `page.get_text("dict")` | **different schema** (`PageResult`) |
| `page.find_tables().tables[i].extract()` | `page.find_tables()[i].rows` | plus `Table.markdown`, `Table.bbox` |
| `page.get_pixmap(dpi=...)`, `pix.save()`, `pix.tobytes("png")` | same | `save()` never overwrites |
| `page.rect`, `page.rotation` | same | `rect` is `Box(x0, y0, x1, y1)` |
| editing, annotations, forms, signatures, OCR, other formats | not supported | |

## Performance

Seconds on 9 distinct real public-sector documents (private, 9–940 pages). Windows 11, Python 3.15, 16 logical cores, pypdfium2 5.14.0 (PDFium 156.0.8076.0), PyMuPDF 1.28.2. The PC was shared with other work, so numbers are noisy; both engines ran back to back per document, imports excluded.

- **+Tables**: PyMuPDF `get_text("blocks")` + `find_tables()` / sailing_pdf `extract()` (0.2.0 measurement, wall time)
- **Export**: the above plus 96 DPI page PNGs and embedded images written to disk / sailing_pdf `extract(output_dir)`
- **×8**: `workers=8`

| Document | +Tables PyMuPDF | +Tables sailing | +Tables sailing ×8 | Export PyMuPDF | Export sailing | Export sailing ×8 |
|---|---:|---:|---:|---:|---:|---:|
| 940 pp., all `/Rotate` | 39.82 | 9.12 | **2.80** | 142.22 | 59.94 | 13.06 |
| 651 pp., dotted rules | 130.31 | 19.99 | **4.63** | 180.58 | 34.06 | 8.77 |
| 213 pp. | 8.36 | 1.65 | **1.08** | 16.02 | 3.56 | 1.81 |
| 87 pp., two columns, tables | 70.12 | 4.55 | **1.47** | 46.73 | 8.63 | 2.15 |
| 29 pp., vector-heavy | 22.66 | 2.56 | 2.39 | 17.09 | 3.98 | **1.32** |
| 22 pp., HWP | 10.65 | **1.07** | 1.20 | 14.62 | 2.08 | 1.31 |
| 19 pp. | 0.51 | **0.31** | **0.31** | 2.01 | 1.30 | 1.12 |
| 17 pp., slides | 0.62 | **0.32** | **0.32** | 1.77 | 1.84 | 1.34 |
| 9 pp. | 0.23 | **0.14** | 0.15 | 0.94 | 0.94 | 1.00 |
| **Total** | **283.3** | **39.7** | **14.4** | **422.0** | **116.3** | **31.9** |

- In total, extraction with tables is **7.1x** faster (**19.7x** with `workers=8`) and export **3.6x** (**13.2x**). The more vector rules, the larger the gap. This table is the 0.2.0 measurement and does not include the later text-path work.
- The 29-page document that exceeded a 120 s limit now takes 2.6 s with tables and 4.0 s to export (1.3 s with `workers=8`), against 22.7 s / 17.1 s for PyMuPDF.

### Text only

CPU seconds for PyMuPDF `get_text()` and sailing_pdf `analyze_pdf()` (reading-order analysis included) in one process with one worker; each document ran 5 times in fresh processes, alternating engines, and the fastest run is shown.

| Document | PyMuPDF | sailing pure Python | sailing native core | sailing native core + patched PDFium |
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

- **Native core** (the optional C extension `sailing_pdf._native`, included in platform wheels): **1.3x** PyMuPDF's time in total, against 2.6x for pure Python, with byte-identical results. Installs without a compiler, or `SAILING_PDF_PURE_PYTHON=1`, run the pure-Python code.
- With **patched PDFium** (text-only parsing, font caches and leaner text-run handling, see [pdfium/](pdfium/README.md)) the total is **0.55x** (median over runs 0.56x), and each of the 9 documents is **as fast as PyMuPDF or faster**. The 940-page document takes 0.86 s against 1.03 s, the 651-page one 1.30 s against 2.83 s. pypdfium2's stock binary does not carry the patch; when present it is detected and used for text-only calls only.
- Stock PDFium spends 1.14x PyMuPDF's whole time just loading pages and building text pages (C++); the patched build 0.40x (in-memory input, medians). On small documents the engines are within about 0.1 s.

Reproduce with `python benchmarks/speed.py file.pdf --workers 8` (measures PyMuPDF too when installed; prints timings only).

## Accuracy

- **Reading order**: `python benchmarks/reading_order.py` builds synthetic pages with known order (two columns, full-width headings, narrow gutters, three columns, one column) and draws them twice. Drawn column by column, PyMuPDF `get_text()` scores 0.997 and sailing_pdf 1.000; drawn in shuffled order, PyMuPDF `get_text()` scores 0.230, `get_text(sort=True)` 0.549 and sailing_pdf 1.000 (LCS ratio). Synthetic pages do not guarantee accuracy on every real document.
- **Tables**: on 9 distinct real documents (1,987 pages), sailing_pdf finds 459 of the 461 tables pdfplumber 0.11.9 finds, with the same area and grid, and 99.05% identical cell text. Most differences are private-use-area symbol glyphs that sailing_pdf drops; excluding them, about 99.9%.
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
| `page.find_tables()` | tuple of `Table`: `rows` / `content` / `markdown` / `bbox` |
| `page.get_pixmap(dpi=96)` | `Pixmap`: `save()` / `tobytes(output)` / `to_pil()` / `close()` |
| `page.extract(dpi=96)` | `PageResult` |
| `extract(source, output_dir=None, *, dpi=96, workers=1, tables=True, ...)` | `DocumentResult`: `text` / `markdown` / `pages` / `to_dict()` / `to_json()` |
| `analyze_pdf(source, settings=None, password="")` | text layout only (`LayoutResult`) |

`Page.number` is zero-based; `PageResult.number` is one-based. JSON `schema_version` is `1`. `blocks[].bbox` `{x, y, w, h}` are **pixels at the chosen DPI from the visible page's top-left**; `blocks[].rect`, `page.rect`, `Table.bbox`, `get_text("words"/"blocks")`, `LayoutResult` and `diagnostics.split_x` are **points from the visible page's top-left** (`pixel = point × dpi / 72`). CropBox, `/Rotate` and Form XObject transforms are applied.

**Concurrency**: PDFium is not thread-safe, even across documents. sailing_pdf serializes every PDFium call with a process-wide lock, so thread pools (FastAPI and similar) cannot crash it, but threads do not add speed. For throughput use `workers=N`. Workers start as plain Python subprocesses, not multiprocessing, so no `if __name__ == "__main__":` guard is needed; small documents run sequentially to avoid the start-up cost. Direct pypdfium2 calls in the same process are outside this lock.

## Reading order and diagnostics

- Rows, lines and paragraphs come from per-glyph PDFium coordinates. Two columns are detected from repeated lines on both sides of a gutter. Full-width headings and rows split the page into bands, each read **left column top to bottom, right column top to bottom, then the full-width row**. Paragraphs break at vertical gaps, numbered headings and changes of type size (headings, captions, footnotes).
- Each page is classified independently; a later form or table page cannot change an earlier paper page.
- `/Rotate` pages are handled the same way when their text reads left to right on screen. Pages dominated by vertical, sideways or right-to-left text keep PDFium's content order.
- Rotated glyphs on a horizontal page (arXiv margin stamps, vertical axis titles, vertical diagram labels) stay out of horizontal lines and follow the page's text as whole paragraphs; inside a table cell they belong to that cell. Glyphs turned one by one on a level baseline, such as some producers' italics, stay in the text.
- Pages with three or more prose columns (IRS instructions, statistical reports) are `multi_column`: each band under a full-width heading is read column by column, left to right. Pages of short aligned cells (tables) keep row order.
- Filled form fields and text annotations read in place ("Applicant name: Jane Q Example"). PDFium flattens annotations in a second open copy of the file, and the flattened page is used only if every character of the original survives. The file never changes.
- Ruled tables come from PDFium vector paths; borderless tables only from short cells aligned in at least three rows and three columns. Table areas are removed from prose; tables and images are inserted without breaking column order. Slide frames and one-cell boxes are not tables.

Diagnostic `kind`: `two_column`, `single_column`, `blank`, `multi_column`, `unsupported_layout`, `unsupported_rotation`, `unsupported_text_direction`, `unreadable`.
Warnings: `no_text_layer`, `low_column_confidence`, `more_than_two_columns`, `rotation_not_supported`, `text_direction_not_supported`, `rotated_tables_not_extracted`, `text_direction_tables_not_extracted`, `partially_clipped_table_not_extracted`, `table_detection_failed`, `vector_graphics_too_complex_for_tables`, `table_only_page`, `page_load_failed`, `page_not_rendered`, `image_skipped_pixel_limit`, `image_extraction_failed`.

## Limitations and limits

- Damaged files PDFium cannot open fail with `pdf_open_failed`: 8 of the 678 files in the pdf.js regression corpus. PyMuPDF recovers content from one of them (Brotli-compressed streams, a new PDF 2.0 filter).
- **No OCR.** Scanned pages without a text layer render, but return no text and `no_text_layer`.
- Multi-column pages mixed with chart labels, overlapping text, irregular magazine layouts and complex figures or tables across columns have no guaranteed reading order.
- The first table row becomes the Markdown header. Merged cells become a rectangular grid with empty cells; rowspan/colspan are not reconstructed. Tables cut by the CropBox are skipped with a warning.
- JPEGs with an SMask are exported byte for byte, without transparency (as PyMuPDF's `extract_image()` does).
- Defaults: 1 GiB PDF, 10,000 pages, 400,000 characters per page, 40 million pixels per page PNG or decoded image, 10 billion exported pixels and 100,000 images in total, 64 million text+Markdown characters, 256 MiB JSON, DPI 36–300. Exceeding a document-wide limit fails instead of truncating. A problem with one page or one image (it cannot be loaded, exceeds the render or decode budget, or has no renderable area) skips only that item, with a page warning.

```python
settings = sailing_pdf.Settings(max_pages=100, max_pdf_bytes=50 * 1024 * 1024)
result = sailing_pdf.extract("document.pdf", settings=settings)
```

Limits are not a time limit or a parser sandbox. Servers processing untrusted PDFs should add process isolation and timeouts.

## Development

```bash
python -m pip install -e ".[test]"
python setup.py build_ext --inplace   # optional: native core
python -m pytest
python benchmarks/reading_order.py
python benchmarks/conservation.py your.pdf   # no lost or repeated text
```

Tests use synthetic PDFs only. The Korean-text test finds Malgun Gothic on Windows; elsewhere set `SAILING_PDF_TEST_FONT` (the test is skipped otherwise). `tests/test_native.py` checks that the native core and pure Python give identical results. See [CHANGELOG.md](CHANGELOG.md).

## License

**Project-owned code is currently released under the Apache License 2.0.** See [LICENSE](LICENSE), provenance in [NOTICE](NOTICE) and dependencies in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

**The license of project-owned code may change in future releases.** Any change will be stated for that release and does not retroactively revoke rights granted for versions already released under Apache-2.0. It is limited to code the copyright holders have the right to relicense. Contributions and third-party dependencies keep their own rights and licenses.

| Component | Role | License |
| --- | --- | --- |
| sailing_pdf (including internal paper_columnfix and tables) | API, layout, table detection | Apache-2.0 |
| [pypdfium2](https://github.com/pypdfium2-team/pypdfium2) | PDFium Python binding | Apache-2.0 OR BSD-3-Clause |
| [PDFium](https://pdfium.googlesource.com/pdfium/) | native PDF engine | BSD-style plus build-specific third-party terms |
| [Pillow](https://github.com/python-pillow/Pillow) | image buffers and encoding | MIT-CMU (HPND family) |

Table detection re-implements the method documented by pdfplumber (MIT) on PDFium; pdfplumber is not a dependency (notice in THIRD_PARTY_NOTICES.md). When redistributing binaries, wheels, executables or containers, keep the exact builds' LICENSE/NOTICE files and PDFium's third-party notices. [pypdfium2 licensing](https://github.com/pypdfium2-team/pypdfium2#licensing)
