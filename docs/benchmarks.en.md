# Benchmarks

[← README](../README.en.md) · [User guide](guide.en.md) · [한국어](benchmarks.md) · **English** · [简体中文](benchmarks.zh-CN.md) · [日本語](benchmarks.ja.md)

- [Speed](#speed)
  - [Text + tables, export](#text--tables-export)
  - [Text only](#text-only)
- [Accuracy](#accuracy)

## Speed

Seconds on 9 distinct real public-sector documents (private, 9–940 pages).

- Environment: Windows 11, Python 3.15, 16 logical cores, sailing engine (based on PDFium 156.0.8076.0), PyMuPDF 1.28.2
- The PC was shared with other work, so numbers are noisy; both engines ran back to back per document, imports excluded.
- Reproduce with `python benchmarks/speed.py file.pdf --workers 8` (measures PyMuPDF too when installed; prints timings only).

### Text + tables, export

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

- **sailing_pdf (bundled engine)**: **0.55x** in total (median over runs 0.56x), and each of the 9 documents is as fast as PyMuPDF or faster. For calls that need text alone, the bundled engine parses text only and skips paths, colors and image data ([pdfium/](../pdfium/README.md)).
- **pypdfium2 engine** (installations without the bundled engine): 1.3x PyMuPDF's time with the native core and 2.6x with pure Python (`SAILING_PDF_PURE_PYTHON=1` or no compiler), with results byte-identical to the bundled engine's.
- Comparing the engines alone (loading pages and building text pages, C++), stock PDFium takes 1.14x PyMuPDF's whole time and the bundled engine 0.40x (in-memory input, medians). On small documents the difference is about 0.1 s.

## Accuracy

| Measure | Result | Reproduce |
| --- | --- | --- |
| Reading order (synthetic) | on pages drawn in shuffled order, sailing_pdf **1.000**, PyMuPDF 0.230 (`sort=True` 0.549) | `benchmarks/reading_order.py` |
| Tables (9 real documents) | **458** of the 461 tables pdfplumber finds, **98.9%** identical cell text (PyMuPDF 383, 93.4%) | — |
| Table structure (synthetic) | detection, structure and cells all **1.0** (0.3.3: 0.875 / 0.5 / 0.72) | `benchmarks/tables.py` |
| Glyph conservation | **0** lost or repeated glyphs on 2,343 pages of 18 documents | `benchmarks/conservation.py file.pdf` |
| Robustness | **0** crashes or hangs on the 678-file pdf.js corpus | — |

**Reading order.** Synthetic pages with known order (two columns, full-width headings, narrow gutters, three columns, one column) are drawn twice and scored by LCS ratio. Drawn column by column, PyMuPDF `get_text()` scores 0.997 and sailing_pdf 1.000; drawn in shuffled order, PyMuPDF `get_text()` scores 0.230, `get_text(sort=True)` 0.549 and sailing_pdf 1.000. Synthetic pages do not guarantee accuracy on every real document.

**Tables.** On 9 distinct real documents (1,987 pages), sailing_pdf finds 458 of the 461 tables pdfplumber 0.11.9 finds in the same area (IoU 0.9 or more), 456 of them with the same grid, and 98.9% identical cell text. By the same measure PyMuPDF `find_tables()` reaches 383, 335 and 93.4%, and reports 553 tables pdfplumber does not (sailing_pdf: 2). Most remaining differences are overlapping cells, where pdfplumber repeats the same characters in several cells and sailing_pdf puts them in one, and private-use-area symbol glyphs that sailing_pdf drops.

**Table structure.** Detection (precision and recall), structure (the exact grid, merged cells included) and cells (position, span and text) are scored separately, on synthetic tables with known answers (a ruled grid, merged and empty cells, a two-level header, a borderless table, ruled and borderless tables on one page) and on pages that hold none (two-column prose, a diagram or scattered labels beside a ruled table). 0.3.4 scores 1.0 on all 8 tables; by the same measure 0.3.3 reaches recall 0.875, structure 0.5 and cells 0.72. A missed table counts as a failure, never left out of an average. Labelled documents of your own are scored per document family and split (development/test) with `--labels folder` (format in the script).

**Glyph conservation.** Across 18 documents (the corpus above plus 9 public ones: arXiv papers, IRS form and instructions, a US Census report, Apple's 10-K and more), all 2,343 pages that go through layout analysis satisfy "PDFium glyphs = text + table cells" with tables included. The other pages keep PDFium's content order because of their text direction. Private-use icon glyphs are dropped on purpose.

**Robustness.** On the mozilla/pdf.js test corpus (678 files under 2 MB: damaged xref tables, Type3 fonts, rotation, Arabic, forms, annotations...), 665 files succeed, the same as raw PDFium. Every file with text yields at least 90% of PDFium's raw text, and the 58 files with forms or annotations read 3,202 more characters.

> Raw character counts against PyMuPDF can mislead: for a HWP title drawn 19 times with tiny offsets as a shadow effect, PyMuPDF extracts it 19 times while PDFium extracts the visible copy once.
