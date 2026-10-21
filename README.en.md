<div align="center">

# sailing_pdf

**Fast, local extraction of text, tables and images from PDFs, in reading order**

[![CI](https://github.com/Aminoragit/sailing_pdf/actions/workflows/ci.yml/badge.svg)](https://github.com/Aminoragit/sailing_pdf/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20Linux%20%7C%20macOS-555)](https://github.com/Aminoragit/sailing_pdf/releases)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)

[한국어](README.md) · **English** · [简体中文](README.zh-CN.md) · [日本語](README.ja.md)

</div>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/benchmark-dark.svg">
    <img alt="Total time over 9 real documents: text extraction 2.80 s (PyMuPDF 5.06 s), text and tables 18.4 s (197.5 s), export 79.0 s (288.8 s)" src="docs/assets/benchmark-light.svg" width="640">
  </picture>
</p>

<p align="center"><sub>Total seconds over 9 real public-sector documents (9–940 pages); lower is better. <a href="docs/benchmarks.en.md">Method and per-document results →</a></sub></p>

## Highlights

- ⚡ **Fast**: 1.8x faster than PyMuPDF for text alone, 10.7x with tables (23x with `workers=8`).
- 📖 **Reading order from geometry**: two- and three-column papers, rotated pages and filled form values read in place, judged from glyph positions.
- 📊 **Tables, cell by cell**: ruled and borderless tables, with merged cells as `row_span` / `column_span`.
- 🛡️ **Robust**: no crashes or hangs on the 678-file pdf.js regression corpus; safe to call from threads.
- 🔒 **Local only**: no network, external API or LLM calls; errors never contain document text or paths.
- ⚖️ **Apache-2.0**: unlike PyMuPDF (AGPL), usable in commercial products as is.

It ships with its own PDF engine (a PDFium build patched for text extraction) and a C layout core.

## Installation

Requires Python 3.10+. It is not on PyPI yet, so download the wheel for your platform from the [releases](https://github.com/Aminoragit/sailing_pdf/releases).

```bash
python -m pip install sailing_pdf-0.3.4-cp310-abi3-win_amd64.whl
```

There is one wheel per platform, and its only dependency is Pillow. For a script that picks the matching wheel, and for source installs, see the [installation guide](docs/guide.en.md#installation).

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

## Migrating from PyMuPDF

`open()` / `get_text()` / `find_tables()` / `get_pixmap()` have the same shape as in PyMuPDF.

```diff
- import fitz
- doc = fitz.open("document.pdf")
- rows = doc[0].find_tables().tables[0].extract()
+ import sailing_pdf
+ doc = sailing_pdf.open("document.pdf")
+ rows = doc[0].find_tables()[0].rows
```

It is read-only and not a complete PyMuPDF replacement: there is no editing, annotation or OCR support, and `get_text("dict")` has a different schema. The full mapping is in the [user guide](docs/guide.en.md#pymupdf-mapping).

## Documentation

- **[User guide](docs/guide.en.md)**: installation options, API and coordinates, CLI, concurrency, diagnostics, limits
- **[Benchmarks](docs/benchmarks.en.md)**: how speed and accuracy were measured, with per-document results
- **[sailing engine](pdfium/README.md)**: the PDFium text-extraction patch and its build
- **[Changelog](CHANGELOG.md)**: changes per release

## Limitations

- **No OCR.** Scanned pages without a text layer render, but return no text.
- Irregular magazine layouts and overlapping text have no guaranteed reading order.
- Servers processing untrusted PDFs should add process isolation and timeouts.

## Development

```bash
python -m pip install -e ".[test]"
python -m pytest
```

## License

[Apache-2.0](LICENSE). Notices for the bundled engine (PDFium, BSD-3-Clause) and other components are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Future releases may change the license, but rights granted for released versions are never revoked retroactively ([details](docs/guide.en.md#license)).
