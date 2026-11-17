# sailing_pdf speed after the 2026-11-12 changes

> Later numbers, with the reading-order speed-ups: [2026-11-17](performance-audit-2026-11-17.md).

The working tree after the speed changes (base `76f20b2`, 0.5.0) against the 0.5.0 code and PyMuPDF 1.28.2, on the
12 public documents of the [2026-11-11 audit](performance-audit-2026-11-11.md). Every run is in
[performance-audit-2026-11-12.json](performance-audit-2026-11-12.json).

## Setup

- Linux container (Docker on WSL2, kernel 6.18, 4 CPUs), Python 3.12.16. sailing_pdf runs from the 0.5.0 manylinux
  x86_64 wheel binaries (bundled PDFium engine and C core) with the Python modules of either the working tree or 0.5.0
  copied over them, so both versions use the same native code. PyMuPDF 1.28.2; Tesseract 5.5.3 through tesserocr.
- Fresh process per measurement, imports excluded, 3 rounds with the order shuffled in each round, median reported.
  Peak memory is `ru_maxrss` from `wait4` (the measured process and the children it waited for).
- Whole documents except nist-handbook (first 24 pages). Inputs were copied into the container; reading them through
  the Windows bind mount slowed PyMuPDF in particular.
- The machine was shared. The median run-to-run spread ((max-min)/median) was 21%, mostly on documents that take
  less than 0.1 s. Compare sums and ratios rather than single small timings. The absolute numbers differ from the
  Windows audit of 2026-11-11 for both libraries; compare within one table.

## Results

Sum over the 12 documents, seconds (export: 2 documents).

| Scenario | PyMuPDF 1.28.2 | sailing_pdf, this tree | sailing_pdf 0.5.0 code |
|---|---:|---:|---:|
| text in content order: `get_text()` / `extract_text()` | 1.90 | **1.18** (1.6x faster; per document 1.14x-3.46x, all 12) | (no such API) |
| text in reading order: `get_text()` / `analyze_pdf()` | **1.90** | 8.55 (PyMuPDF 4.5x; per document 2.0x-7.4x) | 10.39 |
| text + tables, OCR off: `get_text("blocks")` + `find_tables()` / `extract()` | 66.30 | **10.88** (6.1x faster; per document 2.9x-9.2x, geometric mean 5.3x) | 11.14 |
| default `ocr="auto"`: PyMuPDF text + tables / `extract()` | **66.30** | 95.33 (OCR on image pages; not the same work) | 121.41 |
| export, OCR off: text + tables + 96 dpi page PNGs + images | 11.27 | **3.34** (3.4x faster) | - |

Peak memory, range over documents:

| Scenario | PyMuPDF | sailing_pdf |
|---|---:|---:|
| text (`get_text()` / `extract_text()`) | 55-77 MB | **30-57 MB** |
| text + tables, OCR off | 58-370 MB | **31-69 MB** |
| default `ocr="auto"` (sailing_pdf with OCR helper) | - | 34-153 MB (0.5.0 code: 33-164 MB) |
| export | 130-131 MB | **89-92 MB** |

Per document, median seconds:

| Document | PyMuPDF text | `extract_text` | `analyze_pdf` | 0.5.0 `analyze_pdf` | PyMuPDF tables | `extract` OCR off | `extract` auto | 0.5.0 auto |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| boe-stability | 0.147 | 0.107 | 0.582 | 0.763 | 4.980 | 0.540 | 8.07 | 12.44 |
| dino-iccv2021 | 0.088 | 0.040 | 0.460 | 0.503 | 1.800 | 0.466 | 0.77 | 0.89 |
| dinov2-v2 | 0.088 | 0.063 | 0.497 | 0.481 | 3.207 | 0.493 | 9.94 | 11.80 |
| ipcc-synthesis | 0.553 | 0.415 | 3.363 | 4.581 | 32.158 | 4.001 | 4.60 | 5.32 |
| irs-1040-2025 | 0.038 | 0.011 | 0.145 | 0.143 | 0.976 | 0.182 | 0.17 | 0.19 |
| jp-constitution-vertical | 0.064 | 0.031 | 0.195 | 0.186 | 0.595 | 0.204 | 0.22 | 0.23 |
| kdi-outlook | 0.531 | 0.262 | 1.514 | 1.955 | 11.576 | 3.078 | 4.97 | 5.00 |
| nasa-eclipse | 0.057 | 0.027 | 0.154 | 0.171 | 1.230 | 0.255 | 14.31 | 18.08 |
| nist-handbook (24 pages) | 0.022 | 0.012 | 0.069 | 0.062 | 0.301 | 0.070 | 14.48 | 20.39 |
| samsung-korean | 0.171 | 0.149 | 1.269 | 1.267 | 7.190 | 1.169 | 12.08 | 13.89 |
| tempo-paired | 0.071 | 0.023 | 0.142 | 0.149 | 1.095 | 0.278 | 25.55 | 33.03 |
| uscis-i9 | 0.072 | 0.036 | 0.162 | 0.123 | 1.189 | 0.141 | 0.18 | 0.17 |

## What changed

| Change | Effect | Result check |
|---|---|---|
| `extract_text(source)` and `Page.get_text("raw")`: text-only parsing, one PDFium call per page for the visible text in content order | The terms of PyMuPDF `get_text()`; faster than it on all 12 documents | New API |
| Duplicate-glyph pass (`_reading_order._clean_nearby`) visits only glyphs that have another glyph in their cell or the 8 adjacent cells, found with set operations on integer cell keys | Together with the next two rows: `analyze_pdf` 10.39 s to 8.55 s (ipcc-synthesis 4.58 to 3.36, kdi-outlook 1.96 to 1.51, boe-stability 0.76 to 0.58) | Below |
| `analyze_pdf` decides layout-independent vector reloads (render check, glyph count bounds, overprint candidates, plot markers) before the first analysis | Pages that need geometry are analyzed once instead of twice | Below |
| Numeric panel evidence is computed once per line and the left side is checked first | Less work on vector-heavy pages | Below |
| Bundled OCR helper is reused between recognitions instead of starting Python and loading the models for every call (about 0.15 s each) | `ocr="auto"` 121.4 s to 95.3 s on the 12 documents | Next section |

Text path: 2,129 per-page digests over 23 documents (the 20 corpus PDFs and 3 real documents) were compared between
the 0.5.0 code and this tree: `analyze_pdf` per page (kind, split, confidence, Markdown, warnings, lines with boxes),
`extract(ocr="off")` page dictionaries and `get_text("words")` for up to 30 pages. The only difference is IRS W-9
p1, the intended reading-order fix for its Part I instructions.

## OCR helper reuse

A reused helper serves framed requests on its pipes. It is bounded like a one-shot call: the request deadline kills
it, a reply above the output limit kills it, it has no console, and it runs in its own Windows job or POSIX process
group, as one-shot calls do, so stopping it leaves no process behind. A request that does not succeed ends the helper. Helpers idle for 30 s are not reused, and a helper
exits by itself after 60 s without requests or when its parent's pipe closes. Each request sets the page segmentation
mode, and every Tesseract variable an earlier request changed is reset to its initial value. Recognition is LSTM only
(`--oem 1`), which keeps no adaptive state between images. A replaced `_process.run_bounded` (a host's or a test's)
still receives every call, and `SAILING_PDF_OCR_REUSE=0` restores one process per call.

Checked on 6 documents: tempo-paired, nasa-eclipse, boe-stability, nist-handbook (24 pages) and kdi-outlook with
`ocr="auto"`, and krihs-202505 p7 with `ocr="force"`:

- 377 pages: Markdown and warnings identical with and without reuse.
- 121 helper requests, made in the same order, with byte-identical replies.
- The 121 one-shot requests replayed through reused helpers in shuffled order: 0 mismatches.
- Time: 86.9 s one-shot vs 68.6 s reused (a first run: 90.0 s vs 67.2 s).

## What remains

- `analyze_pdf` is still 4.5x slower than PyMuPDF's unsorted `get_text()`, because it builds lines, regions and the
  reading order in Python. Use `extract_text()` when content order is enough. Closing the gap further means moving
  line building and region cutting into the C core.
- With `ocr="auto"`, most of the remaining time on scanned and image pages is Tesseract recognition itself, single
  threaded per page. `extract(workers=N)` recognizes pages in parallel.
