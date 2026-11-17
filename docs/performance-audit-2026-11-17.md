# sailing_pdf speed after the 2026-11-17 changes

The working tree after the reading-order and OCR speed-ups (base `76f20b2`, 0.5.0, with the Unreleased changes)
against the 0.5.0 code and PyMuPDF 1.28.2, on the 12 public documents of the
[2026-11-11 audit](performance-audit-2026-11-11.md). Setup and method are those of the
[2026-11-12 measurement](performance-audit-2026-11-12.md): Linux container with 4 CPUs, 0.5.0 wheel binaries with
each version's Python modules, fresh process per run, 3 shuffled rounds, median. Every run is in
[performance-audit-2026-11-17.json](performance-audit-2026-11-17.json).

The machine was shared. The median run-to-run spread ((max-min)/median) was 22%, the 90th percentile 69%; totals of
one library also moved between runs (PyMuPDF text 1.89 s here, 2.22 s and 1.90 s in earlier runs). Compare within
one table. The effect of each change is measured separately below.

## Results

Sum over the 12 documents, seconds (export: 2 documents).

| Scenario | PyMuPDF 1.28.2 | sailing_pdf, this tree | sailing_pdf 0.5.0 code |
|---|---:|---:|---:|
| text in content order: `get_text()` / `extract_text()` | 1.89 | **1.15** (1.6x faster; per document 1.24x-3.32x, all 12) | (no such API) |
| text in reading order: `get_text()` / `analyze_pdf()` | **1.89** | 7.58 (PyMuPDF 4.0x; per document 2.2x-5.7x) | 10.23 |
| text + tables, OCR off: `get_text("blocks")` + `find_tables()` / `extract()` | 67.30 | **10.70** (6.3x faster; per document 2.7x-12.7x, geometric mean 5.8x) | 11.07 |
| default `ocr="auto"`: PyMuPDF text + tables / `extract()` | **67.30** | 82.75 (OCR on image pages; not the same work) | 127.63 |
| default `ocr="auto"` with `workers=4` | - | 62.54 | - |
| export, OCR off: text + tables + 96 dpi page PNGs + images | 11.34 | **3.37** (3.4x faster) | - |

Peak memory, range over documents: text 30-57 MB (PyMuPDF 55-77 MB); text + tables, OCR off, 31-69 MB (PyMuPDF
58-370 MB); default OCR 33-165 MB (0.5.0 code 33-152 MB); export 89-91 MB (PyMuPDF 130-132 MB).

Per document, median seconds:

| Document | PyMuPDF text | `extract_text` | `analyze_pdf` | 0.5.0 `analyze_pdf` | PyMuPDF tables | `extract` OCR off | 0.5.0 OCR off | `extract` auto | 0.5.0 auto | auto, 4 workers |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| boe-stability | 0.138 | 0.108 | 0.455 | 0.513 | 5.993 | 0.471 | 0.548 | 7.34 | 11.79 | 4.45 |
| dino-iccv2021 | 0.096 | 0.034 | 0.368 | 0.467 | 1.791 | 0.352 | 0.451 | 0.70 | 0.84 | 0.77 |
| dinov2-v2 | 0.081 | 0.065 | 0.383 | 0.484 | 2.925 | 0.440 | 0.572 | 8.77 | 11.48 | 5.96 |
| ipcc-synthesis | 0.527 | 0.418 | 3.001 | 4.885 | 31.243 | 3.561 | 4.300 | 4.05 | 5.90 | 2.04 |
| irs-1040-2025 | 0.036 | 0.011 | 0.142 | 0.129 | 0.893 | 0.149 | 0.162 | 0.36 | 0.16 | 0.16 |
| jp-constitution-vertical | 0.061 | 0.030 | 0.222 | 0.184 | 0.525 | 0.198 | 0.218 | 0.22 | 0.23 | 0.20 |
| kdi-outlook | 0.548 | 0.270 | 1.362 | 1.669 | 12.145 | 3.699 | 3.024 | 4.41 | 5.92 | 2.56 |
| nasa-eclipse | 0.055 | 0.024 | 0.132 | 0.175 | 0.987 | 0.221 | 0.229 | 9.28 | 23.04 | 5.99 |
| nist-handbook (24 pages) | 0.016 | 0.010 | 0.058 | 0.056 | 0.280 | 0.066 | 0.069 | 11.15 | 20.31 | 11.59 |
| samsung-korean | 0.210 | 0.139 | 1.170 | 1.378 | 8.165 | 1.231 | 1.169 | 11.76 | 13.86 | 6.38 |
| tempo-paired | 0.061 | 0.019 | 0.148 | 0.162 | 1.184 | 0.170 | 0.170 | 24.57 | 33.97 | 22.30 |
| uscis-i9 | 0.062 | 0.023 | 0.138 | 0.131 | 1.176 | 0.140 | 0.162 | 0.14 | 0.14 | 0.13 |

`workers=4` cut the default OCR run by 24% in total; nist-handbook and tempo-paired gained little.

## Reading-order changes

A profile of `analyze_pdf` showed that most of its time went to checks that run on every page and change almost
none: on ipcc-synthesis, stages that changed at most 2% of pages took about 1.9 s of 3.0 s. The changes skip work
that provably cannot change a page.

| Change | Why the result cannot change |
|---|---|
| Region cuts (`_native_regions.cut`, numeric panels and gutter columns) do not search a sub-region that lacks the lines the evidence test needs: for numeric panels, two disjoint sides of four tick values or three long lines; for columns, `minimum_column_lines` body lines | Without them the test accepts no split of the region or of any part of it, and a search would return the region as one group. Each skipped region's possible work is bounded (per level at most 16 cuts per line plus the guides, at most n - 1 levels), and a page whose bound could reach the budget is searched in full |
| A sub-region reached by both the heading split and the whitespace split is searched once and its result reused, with the work it spent counted again | The search depends only on the region, its order and its depth; counting the work keeps the budget decision |
| `panel_evidence` counts ticks and long lines before its panel and prose tests | Each side needs one of the two; the tests are pure |
| Overprint candidates (`_native_overprints.candidates`) compare only lines whose text occurs twice | A line pairs only with an earlier copy of its text |
| Curved-line detection checks only lines with three turned glyphs in their span, when the work budget cannot run out | A kept line needs three turned glyphs of its own |
| Char-indexed source text is joined without a per-character step when every entry is one character; channel rows use builtin `min`/`max` and read each glyph coordinate once | Same strings and the same arithmetic |

A separate 5-round run of `analyze_pdf` alone: 0.5.0 code 11.25 s, the tree before these changes 9.53 s, this tree
7.71 s (-19% for these changes; ipcc-synthesis 3.88 s to 2.96 s, kdi-outlook 1.55 s to 1.27 s, samsung-korean
1.53 s to 1.25 s).

## OCR changes

On OCR-heavy documents a large share of the time was Python image work around Tesseract, not recognition: on
nasa-eclipse 10.4 s of 15.2 s, on nist-handbook 8.8 s of 14.6 s.

| Change | Why the result cannot change |
|---|---|
| The raster rule probe of OCR tables (`_ocr_tables.raster_rules`) finds the ink runs of each pixel row in the bitmap's bytes with a regular expression, instead of cropping the row and walking its pixels in Python (5.2 s on nasa-eclipse) | The same runs: ink pixels joined across gaps of at most the bridge, with the same length and ink tests; non-grayscale bitmaps keep the pixel walk |
| The color and light text refinements ask PDFium for an image's metadata only when it decides something (the gray test, or a native size), once per loaded page; for a scanned image the call takes about 64 ms | The metadata query has no effect on the page; the tests it was moved past are independent of it |

The bundled Tesseract is built without OpenMP, so one recognition cannot use more threads; pages recognized in
parallel (`workers=`) are the remaining lever for Tesseract time.

A separate 3-round run of default `extract()`: the tree before the OCR changes 93.93 s, this tree 79.87 s (-15%;
nasa-eclipse 12.96 s to 8.98 s, nist-handbook 14.61 s to 11.66 s, tempo-paired 27.89 s to 23.02 s).

## Checks

- 2,129 per-page digests over 23 documents (`analyze_pdf` per page, `extract(ocr="off")` pages, words): identical
  to the 0.5.0 code except IRS W-9 p1, the intended reading-order fix of the Unreleased changes.
- 598 per-page digests (`analyze_pdf`, `extract(ocr="off")`) of the 100 adversarial PDFs: identical to 0.5.0.
- 992 OCR page results (default `extract()` of 8 published documents and the 100 adversarial PDFs, forced OCR of up
  to 8 pages of 3 real documents): identical to the tree before the OCR changes.
- `tests/test_region_cut_equivalence.py` compares every region cut of 100 KDI and Samsung pages with a verbatim copy
  of the replaced cut, also under a small work budget; `tests/test_ocr_rules_equivalence.py` compares the rule probe
  with a verbatim copy of the replaced one on 40 generated scans, plain and faint.

## What remains

- `analyze_pdf` is still 4.0x slower than PyMuPDF's unsorted `get_text()` on this run; every document takes at most
  3 s. Use `extract_text()` when content order is enough.
- With `ocr="auto"`, most of the remaining time on scanned and image pages is single-threaded Tesseract
  recognition; `workers=N` recognizes pages in parallel.
