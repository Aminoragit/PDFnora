<div align="center">

# sailing_pdf

**Fast, local extraction of text, tables and images from PDFs, in reading order**

[![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20Linux%20%7C%20macOS-555)](https://github.com/sailingstone-io/sailing_pdf/releases)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)

[한국어](README.md) · **English** · [简体中文](README.zh-CN.md) · [日本語](README.ja.md)

</div>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/benchmark-dark.svg">
    <img alt="Private set of 9 documents, October 2026 (0.2.0), total time: text extraction 2.80 s (PyMuPDF 5.06 s), text and tables 18.4 s (197.5 s), export 79.0 s (288.8 s)" src="docs/assets/benchmark-light.svg" width="640">
  </picture>
</p>

<p align="center"><sub>Private set: 9 public-sector documents (9–940 pages), measured in October 2026 with version 0.2.0; total seconds, lower is better (<a href="docs/benchmarks.en.md">method</a>). On 12 published documents (<a href="docs/performance-audit-2026-11-17.md">2026-11-17 measurement</a>) sailing_pdf was 6.3x faster with tables and 1.6x faster for plain text in content order; PyMuPDF was faster when sailing_pdf also sorts the text into reading order.</sub></p>

## Highlights

- ⚡ **Fast**: on 12 published documents, `extract()` took 10.7 s against 67.3 s for PyMuPDF `get_text("blocks")` + `find_tables()` (6.3x; OCR off, one process, [2026-11-17 measurement](docs/performance-audit-2026-11-17.md)). For plain text in the PDF's content order, `extract_text()` took 1.15 s against 1.89 s for PyMuPDF `get_text()`, faster on all 12. `analyze_pdf`, which also sorts the text into reading order, took 7.58 s.
- 📖 **Reading order from geometry**: two- and three-column papers, rotated pages and filled form values read in place, judged from glyph positions.
- 📊 **Tables, cell by cell**: ruled and borderless tables, with merged cells as `row_span` / `column_span`.
- 🛡️ **Robust**: no crashes or hangs on the 678-file pdf.js regression corpus; safe to call from threads.
- 🔒 **Local only**: no network, external API or LLM calls; errors never contain document text or paths.
- ✏️ **Editing, merging, annotations**: add, delete, move and rotate pages, merge PDFs, highlight/underline/shape/note annotations, insert text and images, all in the coordinates extraction returns.
- ⚖️ **Apache-2.0**: unlike PyMuPDF (AGPL), usable in commercial products as is.

It ships with its own PDF engine (a PDFium build patched for text extraction) and a C layout core.

## Installation

Requires CPython 3.10–3.15; every version runs the same code and API ([Python versions](docs/guide.en.md#python-versions)). Install version 0.6.1 from GitHub `main`:

```bash
python -m pip install "git+https://github.com/sailingstone-io/sailing_pdf.git@main"
```

**pip includes the OCR engine and Korean/English language data.** Default settings recognize both languages offline after installation. See [supported platforms](docs/guide.en.md#installation).

## Quick start

```python
import sailing_pdf

with sailing_pdf.open("document.pdf") as doc:
    page = doc[0]
    print(page.get_text())              # text in reading order
    print(page.get_text("markdown"))    # tables as Markdown tables

    for table in page.find_tables():
        print(table.rows)               # grid of cell text

    with page.get_pixmap(dpi=144) as pix:
        pix.save("page.png")
```

Extract a whole document in memory, or export it to a folder:

```python
result = sailing_pdf.extract("document.pdf")              # text and tables, no files
print(result.markdown)

sailing_pdf.extract("document.pdf", "output", workers=8)  # large documents in parallel
```

```text
output/
├── document.md          # reading-order text + tables + image links
├── document.json        # pages, blocks, coordinates, table cells, diagnostics
├── page-0001.png        # rendered page
└── image-<sha256>.png   # embedded images (JPEGs byte for byte)
```

It works from the command line too:

```bash
sailing-pdf document.pdf                          # Markdown on stdout
sailing-pdf document.pdf --format json            # structured JSON
sailing-pdf document.pdf -o output --workers 8    # export to files
```

## Main methods

| Method / property | Result |
| --- | --- |
| `open(source, settings=...)`, `doc[i]` | Document and page access |
| `extract(source, output_dir=None, ...)` | Whole-document text, tables and optional exports |
| `extract_isolated(source, ...)` | Extraction with process, time and memory limits |
| `page.extract()`, `page.get_text(format)` | Structured blocks or text / markdown / dict / words / blocks |
| `extract_text(source)`, `page.get_text("raw")` | Text in the PDF's content order: the fastest path, on the terms of PyMuPDF `get_text()` |
| `page.find_tables()`, `page.get_pixmap(dpi=...)` | Tables / cells and rendered page |
| `doc.metadata`, `doc.get_toc()` | Metadata and outline |
| `result.to_dict()`, `result.to_json()` | Serializable extraction results |
| `block.reading_order`, `.reading_zone_path`, `.rect` | Actual reading sequence, zone path and coordinates |
| `doc.insert_pdf(source)`, `new_page()`, `delete_page(s)`, `move_page()`, `page.set_rotation()` | Merging; adding, deleting, moving and rotating pages |
| `page.add_highlight_annot(rects)` and other `add_*_annot`, `page.annots()`, `delete_annot()` | Highlight, underline, strikeout, squiggly, rectangle, circle, ink and note annotations |
| `page.insert_text(point, text)`, `page.insert_image(rect, ...)` | Insert text and images |
| `page.search_for(text)`, `page.replace_text(old, new)`, `page.delete_text(target)`, `doc.replace_text(old, new, pages=...)` | Find and edit existing text |
| `doc.save(path)`, `doc.tobytes()` | Write the edited document (the input stays unchanged) |

## True Human Reading example

The Korean KRIHS report contains two printed pages per PDF page, small type, footnotes and a dashed table. Left: actual native reading order, selected PDF page 7 in **0.020 s**. Right: actual OCR/THR order from IRS W-9 page 2 in **4.435 s**. Numbers combine consecutive output blocks; they are not measured eye tracking.

| Korean report: native reading sequence | IRS W-9: forced OCR / THR |
| --- | --- |
| <a href="docs/assets/real/korean-order-path.png"><img src="docs/assets/real/korean-order-path.png" width="420" alt="Korean report: finish the left column and footnote, then move to the right column and table"></a> | <a href="docs/assets/real/w9-thr-path.png"><img src="docs/assets/real/w9-thr-path.png" width="420" alt="W-9 instructions: actual OCR/THR path from the complete left column to Foreign person and Backup Withholding on the right"></a> |

[Korean text, source crops and extracted output](README.md#real-docs) · [Korean OCR/THR path](docs/assets/real/korean-thr-path.png) · [Raw results](docs/assets/real/results.json) · [Reproduction and source attribution](docs/real-document-examples.md).

Version 0.4.2 restores the Korean OCR table's headers and stage labels, plus typewritten `forces` and `equation:`, from the original pixels. The complete 10-row, 3-column table and the typewritten paragraph match their references. Earlier fixes for 30 missing cells, table order and W-9 instructions remain covered. [Before/after evidence and limits](docs/ocr-label-repair.md). This does not establish error-free recognition of arbitrary documents.

| Document / mode | Pages actually processed | Total seconds | Average per processed page |
| --- | --- | ---: | ---: |
| KRIHS Korean report, default | **All 13** | **1.055** | **0.081** |
| IRS W-9, default | **All 6** | **0.084** | **0.014** |
| NBSIR 73-218, default, existing OCR layer included | **All 46** | **2.608** | **0.057** |
| KRIHS, forced OCR/THR | **Only page 7** | **2.616** | **2.616** |
| W-9, forced OCR/THR | **Only page 2** | **4.435** | **4.435** |
| NBSIR 73-218, forced OCR/THR | **Only page 7** | **1.675** | **1.675** |

Full-document correctness is not asserted. [Measurement conditions and observed errors](docs/real-document-examples.md).

## Editing, merging and annotations

```python
with sailing_pdf.open("report.pdf") as doc:
    page = doc[0]
    blocks = page.extract().blocks
    page.add_highlight_annot(blocks[0].rect, content="check")   # extracted coordinates as they are
    page.add_rect_annot(blocks[-1].rect, color=(0, 0, 1), width=2)
    page.add_text_annot((545, 60), "Recheck the numbers")
    page.insert_text((60, 450), "Reviewed", fontsize=13)

    doc.insert_pdf("appendix.pdf")       # merge: append the pages of another PDF
    doc.move_page(-1, 0)
    doc.delete_page(1)
    doc.save("reviewed.pdf")             # the input file is never changed
```

<img src="docs/assets/readme-edit.png" width="520" alt="The editing example run on examples/report.pdf and saved: highlighted title, table outline, note icon, inserted line">

**Replace and delete existing text.** `pages=[0]` selects the first page. Omit `pages` to search every page.

```python
with sailing_pdf.open("examples/report.pdf") as doc:
    doc.replace_text("Quarterly Sales Report", "Quarterly Sales Review", pages=[0])
    doc[0].delete_text("strong ")
    doc.save("revised.pdf")
```

<img src="docs/assets/readme-text-edit.png" width="520" alt="Saved revised.pdf in full, with the title Quarterly Sales Review and the word strong removed from the body">

Positions are visible top-left points, exactly as in `block.rect` and `get_text("words")`, also on rotated pages. Annotations are saved with appearance streams, so every viewer shows them. Text outside Latin-1 (Korean, for example) needs `fontfile=`, a TrueType/OpenType font that is embedded whole.

## Documentation

- **[User guide](docs/guide.en.md)**: installation options, API and coordinates, CLI, concurrency, diagnostics, limits
- **[Benchmarks](docs/benchmarks.en.md)**: how speed and accuracy were measured, with per-document results
- **[sailing engine](pdfium/README.md)**: the PDFium text-extraction patch and its build
- **[Changelog](CHANGELOG.md)**: changes per release

## Limitations

- Built-in local Korean/English OCR handles scans without a usable text layer, including mixed native/scan pages, with bounded pixels, threads and time. pip installs the runtime and both language models; recognition works offline.
- True Human Reading provides hierarchical zones, headers, column centers, dividers, panel borders and number anchoring. Ambiguous layouts and poor scans still need review.
- `extract(..., isolated=True)` / `extract_isolated()` isolate PDF opening too, with a default 60 s deadline and 512 MiB memory budget. This is process/resource containment, not an OS permission sandbox.
- Editing existing text requires a bundled engine with text editing support. Use a dedicated redaction tool for sensitive data, which may also appear in metadata, bookmarks, annotations or the structure tree. Form filling, encrypted saving and metadata editing are unsupported.

See the [OCR, THR and isolation guide](docs/ocr-and-isolation.md) for configuration and measured synthetic results.

## Development

```bash
python -m pip install -e ".[test]"
python -m pytest
```

## License

[Apache-2.0](LICENSE). Notices for the bundled engine (PDFium, BSD-3-Clause) and other components are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Future releases may change the license, but rights granted for released versions are never revoked retroactively ([details](docs/guide.en.md#license)).
