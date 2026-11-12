# sailing_pdf performance audit, 2026-11-11

Measurement only. No file under `sailing_pdf/`, `tests/`, `benchmarks/`, `.github/`, README or CHANGELOG was changed.
Raw numbers (every run, every profile) are in [performance-audit-2026-11-11.json](performance-audit-2026-11-11.json).
Scratch scripts and intermediate files are in `.venv/perf-audit/`.

## Summary

The machine was shared with other agents running tests. System CPU load during the speed runs had a median of 31%
(range 13-72%). Read absolute seconds as indicative. Ratios between engines are more reliable because every run is a
fresh process and runs were shuffled within each of the 3 rounds. The median run-to-run spread ((max-min)/median) was
12%, the 90th percentile 24%, and the maximum 53% (one slow PyMuPDF run on boe-stability).

Public documents, 12 PDFs of different types, `workers=1`, median of 3 runs:

| Scenario (speed.py definitions) | PyMuPDF 1.28.2 | sailing_pdf, OCR=off | sailing_pdf, default OCR=auto |
|---|---:|---:|---:|
| text: `get_text()` vs `analyze_pdf` | **2.02 s** | 7.15 s (PyMuPDF 3.5x faster; per document 1.06x-6.2x) | 7.65 s |
| text + tables: `get_text("blocks")`+`find_tables()` vs `extract()` | 71.1 s | **11.0 s (6.5x faster; per document 2.9x-9.6x, geometric mean 5.1x)** | 149.6 s (OCR on image pages) |
| export (2 documents) | 14.0 s | **2.7 s (5.3x faster)** | 17.1 s |

- The README's text claim ("1.8x faster than PyMuPDF") does not hold on these public documents. PyMuPDF is faster on
  all 12. The closest is kdi-outlook (0.57 s vs 0.61 s) and the farthest is ipcc-synthesis (0.60 s vs 3.74 s).
- The table claim holds in direction but not in size: 6.5x on the summed time (README: 10.7x on 9 private documents).
- With default settings sailing_pdf OCRs image-dominated pages, which PyMuPDF does not do. It is therefore 2x slower
  in total, driven by nist-handbook, tempo-paired, nasa-eclipse, boe-stability, samsung-korean and dinov2-v2. That is
  not a like-for-like comparison.
- Memory, text + tables, OCR off: sailing_pdf peak process-tree RSS is 37-74 MB vs 56-382 MB for PyMuPDF. With OCR
  the tree peaks at 115-231 MB because of OCR helper processes. `analyze_pdf` keeps one Python object per glyph in
  its result (120 MB RSS on ipcc-synthesis vs 65 MB for `extract`).
- Speed is not bought with lost text: output character counts match PyMuPDF within 1%. With OCR off, the
  conservation check finds 0 lost / 0 repeated glyphs on 8 of 12 documents (details in 2.4).

Where the time goes (OCR off), from section 3:

- On English text documents, one stage dominates: `_reading_order._clean_nearby`, the duplicate-glyph pass. It takes
  29-41% of the time on ipcc-synthesis and dinov2-v2. It runs on almost every page because ligature pieces ("fi",
  "fl") share one box, which trips the fast-path test.
- On vector-heavy pages (kdi-outlook), Python ctypes walks over page objects dominate. The visibility probe's cover
  scan and per-glyph candidate loop take 41% and found nothing on that document. The table background filter takes
  another 14%.
- PDFium itself (page parse, text page build, char and path reads) is 16-27% on text documents, 31-35% on image-heavy
  documents and 38-55% on AcroForms.
- `analyze_pdf` reloads 6-91% of pages with path parsing and analyzes them twice (ipcc-synthesis 47%). On
  ipcc-synthesis that makes the "text only" call as slow as `extract()` with tables.
- OCR=auto costs +9% on pages where it ends up running no OCR (A/B over 669 pages). On pages that do get OCR, 65% of
  the time is in helper processes, and each launch has a fixed cost of about 0.19 s.

The top 5 result-preserving candidates are in section 5. Four of them were implemented as scratch variants and checked
against the original functions on corpus pages. All four gave identical outputs:

| # | Change | Measured on | Speed-up of the stage | Whole-run effect |
|---|---|---|---:|---:|
| 1 | Exact rewrite of `_clean_nearby` (C port better) | 286 slow-path pages, 4 docs, 0 mismatches | 1.8x (Python) | IPCC extract -13%, analyze -16% (Python); C port up to -29%/-37% |
| 2 | Visibility cover scan + candidate loop: skip impossible work | 6 docs, 0 mismatches | 1.8x and 2.7x on KDI | KDI extract about -25% |
| 3 | Table background filter: bounds pre-filter | 5 docs, 0 mismatches | 2.65x on KDI | KDI extract about -7% |
| 4 | Persistent OCR helper process | launch cost measured | - | up to -27% on OCR-heavy docs (estimate) |
| 5 | `analyze_pdf`: decide layout-independent reloads before the first analysis | 8 docs, identical results | - | IPCC -12%, nasa-eclipse -10% (measured) |

## 1. Setup and method

- **Code measured:** a frozen copy of the working tree, `.venv/perf-audit/snapshot/` (git HEAD `3983b65` plus other
  agents' uncommitted edits, mostly in the multi-worker path). Tree hash `3dfb7f9a7287fe26`. The working tree was
  still identical to the snapshot when measurements ended, so every file:line below matches the current files.
- **Engine:** `sailing-pdfium 156.0.8076.0:sailing-text-extraction@sailing` (bundled), C core `_native.pyd` loaded,
  text-only parsing available. Python 3.15.0, Windows, 16 logical CPUs. OCR uses tesserocr through the
  `_tesseract.py` helper process.
- **Speed runs** (`bench_driver.py` / `bench_child.py`): `bench_child.measure` mirrors `benchmarks/speed.py measure()`
  call for call. Imports are excluded from wall time, and each measurement is a fresh process.
  - OCR=off runs pass `Settings(ocr="off")`. `speed.py` itself has no settings argument, so the OCR=off runs use this
    copy rather than `speed.py`.
  - Each child runs inside a Windows Job object, which gives exact process-tree CPU, the number of processes started
    and peak commit. The job's processes' RSS is sampled every 10 ms for peak tree RSS.
  - 3 rounds, order shuffled per round, 234 valid runs. Two round-3 runs processed 0 pages because of a harness edit
    during the run; they were re-measured and the originals are kept, flagged, in the JSON.
- **Pages:** whole documents, except nist-handbook (pages 1-24), because its OCR=auto run takes more than 60 s for
  the whole document.
- **Profiles** (`profile_run.py`):
  - *categories*: wrappers on about 90 stage functions and on coarse PDFium entry points. These include
    `FPDF_LoadPage`, `FPDFText_LoadPage`, `FPDF_RenderPageBitmap` and the C-core `_native.characters` /
    `_native.path_rules`. The wrappers record exclusive time per category, page loads with their call site, text page
    builds and renders with pixel sizes. Instrumentation overhead is 10-20%; shares are what matter.
  - *cProfile* (adds 2.5-3x to Python-heavy code) and *tracemalloc* ran separately.
- **OCR A/B** (`ocrprobe` plan): the same `extract_page` loop on the pages where OCR=auto launched no OCR helper in a
  survey run, OCR=auto vs off, 5 interleaved rounds. Every auto run was verified to start no child process.

Documents (PyMuPDF counts):

| Document | Pages | MB | chars/page | image-dominated pages | drawings/page | form widgets |
|---|---:|---:|---:|---:|---:|---:|
| kdi-outlook.pdf (Korean report) | 181 | 23.5 | 589 | 2 | 430 | 0 |
| ipcc-synthesis.pdf (English report) | 186 | 4.9 | 2984 | 0 | 152 | 0 |
| boe-stability.pdf (financial report) | 100 | 3.7 | 1633 | 0 | 6 | 0 |
| samsung-korean.pdf (Korean report) | 83 | 3.8 | 1445 | 4 | 90 | 246 |
| dinov2-v2.pdf (2-column paper, math) | 32 | 8.0 | 2788 | 0 | 37 | 0 |
| dino-iccv2021.pdf (2-column paper, math) | 11 | 14.1 | 3732 | 0 | 22 | 0 |
| irs-1040-2025.pdf (AcroForm) | 2 | 0.2 | 3964 | 0 | 390 | 199 |
| uscis-i9.pdf (AcroForm) | 4 | 0.5 | 2982 | 0 | 83 | 130 |
| jp-constitution-vertical.pdf (vertical Japanese) | 16 | 0.9 | 1030 | 0 | 0 | 0 |
| nist-handbook.pdf (scan with text layer) | 74 | 3.7 | 633 | 74 | 0 | 0 |
| tempo-paired.pdf (slides) | 24 | 12.0 | 518 | 16 | 91 | 0 |
| nasa-eclipse.pdf (image-heavy) | 47 | 10.2 | 483 | 46 | 10 | 0 |

## 2. Speed vs PyMuPDF (step 1)

Cells: median wall seconds (min-max of 3 runs). Ratio > 1 means sailing_pdf is faster.

### 2.1 Text

| Document | Pages | PyMuPDF s | sailing OCR=off s | sailing default s | PyMuPDF/off | PyMuPDF/default |
|---|---:|---:|---:|---:|---:|---:|
| kdi-outlook.pdf | 181 | 0.57 (0.54-0.60) | 0.61 (0.61-0.69) | 0.61 (0.57-0.65) | 0.94x | 0.95x |
| ipcc-synthesis.pdf | 186 | 0.60 (0.56-0.64) | 3.74 (3.50-3.94) | 4.29 (4.28-5.01) | 0.16x | 0.14x |
| boe-stability.pdf | 100 | 0.17 (0.15-0.17) | 0.43 (0.40-0.47) | 0.44 (0.38-0.46) | 0.39x | 0.38x |
| samsung-korean.pdf | 83 | 0.20 (0.19-0.24) | 0.86 (0.81-0.92) | 0.85 (0.77-0.91) | 0.23x | 0.23x |
| dinov2-v2.pdf | 32 | 0.09 (0.09-0.10) | 0.43 (0.37-0.48) | 0.39 (0.39-0.42) | 0.22x | 0.24x |
| dino-iccv2021.pdf | 11 | 0.09 (0.09-0.09) | 0.35 (0.34-0.38) | 0.35 (0.35-0.37) | 0.26x | 0.26x |
| irs-1040-2025.pdf | 2 | 0.04 (0.03-0.05) | 0.10 (0.10-0.11) | 0.10 (0.10-0.12) | 0.37x | 0.36x |
| uscis-i9.pdf | 4 | 0.08 (0.07-0.08) | 0.14 (0.14-0.18) | 0.14 (0.14-0.14) | 0.54x | 0.56x |
| jp-constitution-vertical.pdf | 16 | 0.06 (0.05-0.07) | 0.14 (0.14-0.15) | 0.14 (0.14-0.15) | 0.39x | 0.39x |
| nist-handbook.pdf (p1-24) | 24 | 0.02 (0.02-0.02) | 0.06 (0.06-0.07) | 0.05 (0.05-0.05) | 0.34x | 0.39x |
| tempo-paired.pdf | 24 | 0.06 (0.06-0.06) | 0.15 (0.15-0.15) | 0.15 (0.15-0.16) | 0.42x | 0.41x |
| nasa-eclipse.pdf | 47 | 0.05 (0.05-0.07) | 0.14 (0.14-0.14) | 0.14 (0.13-0.18) | 0.37x | 0.38x |
| **Sum** | | **2.02** | **7.15** | **7.65** | **0.28x** | **0.26x** |

`analyze_pdf` never runs OCR. The OCR=off vs default difference here is noise: the 5-round paired A/B gives -2.9% on
ipcc-synthesis and +4.6% on kdi-outlook. PyMuPDF `get_text()` returns plain text without reading-order analysis, so
part of the gap is functionality. Sections 3 and 5 show that much of it is avoidable work.

### 2.2 Text + tables

| Document | Pages | PyMuPDF s | sailing OCR=off s | sailing default s | PyMuPDF/off | PyMuPDF/default |
|---|---:|---:|---:|---:|---:|---:|
| kdi-outlook.pdf | 181 | 15.97 (15.04-16.34) | 4.14 (3.86-4.32) | 7.54 (6.85-7.82) | 3.85x | 2.12x |
| ipcc-synthesis.pdf | 186 | 35.90 (31.81-37.47) | 3.75 (3.70-4.46) | 7.17 (6.40-7.31) | 9.57x | 5.01x |
| boe-stability.pdf | 100 | 4.52 (4.48-6.87) | 0.49 (0.47-0.50) | 13.23 (12.86-13.86) | 9.29x | 0.34x |
| samsung-korean.pdf | 83 | 6.81 (6.56-7.92) | 0.81 (0.81-0.98) | 16.78 (14.64-17.35) | 8.37x | 0.41x |
| dinov2-v2.pdf | 32 | 2.39 (2.31-2.45) | 0.48 (0.47-0.53) | 12.93 (12.55-13.51) | 4.96x | 0.19x |
| dino-iccv2021.pdf | 11 | 1.44 (1.38-1.44) | 0.35 (0.34-0.36) | 0.78 (0.73-0.78) | 4.13x | 1.85x |
| irs-1040-2025.pdf | 2 | 0.77 (0.73-0.82) | 0.14 (0.14-0.16) | 0.16 (0.15-0.16) | 5.47x | 4.84x |
| uscis-i9.pdf | 4 | 0.87 (0.82-1.03) | 0.15 (0.15-0.17) | 0.16 (0.16-0.18) | 5.68x | 5.30x |
| jp-constitution-vertical.pdf | 16 | 0.48 (0.43-0.49) | 0.16 (0.16-0.19) | 0.17 (0.17-0.20) | 2.95x | 2.83x |
| nist-handbook.pdf (p1-24) | 24 | 0.25 (0.24-0.27) | 0.07 (0.06-0.07) | 28.18 (27.57-28.68) | 3.71x | 0.01x |
| tempo-paired.pdf | 24 | 0.91 (0.86-1.00) | 0.20 (0.18-0.25) | 40.50 (39.35-42.15) | 4.56x | 0.02x |
| nasa-eclipse.pdf | 47 | 0.82 (0.79-0.82) | 0.22 (0.22-0.23) | 22.04 (20.78-23.15) | 3.75x | 0.04x |
| **Sum** | | **71.14** | **10.97** | **149.64** | **6.48x** | **0.48x** |

OCR helper launches per default run (the job counts a python.exe and its conhost.exe per launch): kdi 2, ipcc 5,
boe 19, samsung 9, dinov2 14, dino 1, nist (24 p.) 29, tempo 45, nasa-eclipse 26. Tables found, PyMuPDF / sailing:
95/69 (kdi), 69/28 (ipcc), 5/5, 94/57, 3/12, 15/8, 7/4, 10/8, 0/0, 0/0, 9/6, 22/1. Table counts differ by design and
are not a quality measure here.

### 2.3 Export (page PNGs at 96 dpi plus embedded images)

| Document | Pages | PyMuPDF s | sailing OCR=off s | sailing default s | peak RSS MB PyMuPDF / off / default |
|---|---:|---:|---:|---:|---:|
| boe-stability.pdf | 100 | 11.29 (10.08-11.93) | 1.81 (1.80-1.88) | 15.83 (14.52-16.28) | 125 / 77 / 184 |
| dino-iccv2021.pdf | 11 | 2.70 (2.68-3.03) | 0.84 (0.83-0.93) | 1.22 (1.20-1.28) | 123 / 82 / 117 |

### 2.4 CPU, memory and text conservation

CPU, text + tables (process tree, timed region): PyMuPDF and sailing OCR=off use one core, so CPU ≈ wall (for
example 15.91 s vs 4.22 s on kdi). With OCR the tree CPU includes the helpers: tempo-paired 40.8 s CPU for 40.5 s
wall, because helpers run one at a time.

Peak process-tree RSS (MB, sampled every 10 ms; median of 3):

| Document | text: PyMuPDF / sailing | tables: PyMuPDF / sailing off / sailing default |
|---|---:|---:|
| kdi-outlook.pdf | 77 / 72 | 93 / 74 / 201 |
| ipcc-synthesis.pdf | 70 / **120** | **382** / 65 / 123 |
| boe-stability.pdf | 60 / 64 | 69 / 48 / 183 |
| samsung-korean.pdf | 61 / 66 | 73 / 51 / 191 |
| dinov2-v2.pdf | 62 / 52 | 76 / 50 / 231 |
| dino-iccv2021.pdf | 69 / 48 | 86 / 59 / 115 |
| irs-1040-2025.pdf | 54 / 39 | 71 / 40 / 41 |
| uscis-i9.pdf | 59 / 54 | 71 / 53 / 54 |
| jp-constitution-vertical.pdf | 55 / 40 | 59 / 37 / 38 |
| nist-handbook.pdf (p1-24) | 53 / 37 | 56 / 37 / 145 |
| tempo-paired.pdf | 64 / 41 | 80 / 51 / 224 |
| nasa-eclipse.pdf | 60 / 39 | 73 / 45 / 171 |

RSS after imports is 33 MB for sailing_pdf and 52 MB for PyMuPDF. The Python heap is small (tracemalloc):

- The per-page transient peak has a median of 0.35-0.73 MB and a maximum of 2.2 MB.
- `extract()` results hold 5.0-5.5 MB for 181-186 pages.
- The exception is `analyze_pdf`: on ipcc-synthesis it keeps 59 MB of Python objects, 43 MB of them glyph objects
  allocated at `paper_columnfix.py:465` (555,899 objects, about 80 B each). Every `TextLine._groups` keeps its glyphs
  so that `words` can be built lazily.

**Output volume** (non-space characters): PyMuPDF / sailing OCR=off are within 1% on every document, for example
554,962 / 554,925 on ipcc and 106,576 / 105,799 on kdi.

**Conservation** (`benchmarks/conservation.py` logic; lost / repeated glyphs against PDFium's visible glyphs):

| Document | OCR=off variant | official script (default OCR=auto) |
|---|---:|---:|
| kdi-outlook.pdf | 10 / 0 | 10 / 15 |
| ipcc-synthesis.pdf | 160 / 30 | 159 / 78 |
| dino-iccv2021.pdf | 2 / 155 | 2 / 155 |
| tempo-paired.pdf | 14 / 3 | 35 / 2655 |
| boe, samsung, dinov2, nist, nasa-eclipse | 0 / 0 | 0 / 2690, 5658, 228, 1553, 394 |
| irs-1040, uscis-i9, jp-constitution-vertical | 0 / 0 | 0 / 0 |

The official script counts OCR text as "repeated" because OCR output is not among the native glyphs. These counts are
the baseline that any optimization below must reproduce exactly.

## 3. Where the time goes (step 2)

### 3.1 Shares of `extract()` (tables on, OCR off), exclusive time per group

| Document | ms/page | PDFium parse | PDFium text page | PDFium char reads (C) | PDFium path reads (C) | PDFium other | glyph post-proc | layout | tables | visibility probes | repair stages | reload/geometry probes | rest |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| kdi-outlook.pdf | 27.2 | 15% | 4% | - | 1% | - | 2% | 4% | 30% | **41%** | 1% | - | 2% |
| ipcc-synthesis.pdf | 27.9 | 10% | 4% | 1% | 1% | - | 7% | **47%** | 17% | 7% | 3% | 1% | 2% |
| boe-stability.pdf | 5.5 | 15% | 8% | 2% | - | 2% | 12% | 21% | 15% | 14% | 3% | 3% | 4% |
| samsung-korean.pdf | 10.5 | 14% | 6% | 1% | 1% | 4% | 5% | 22% | **34%** | 5% | 2% | 2% | 3% |
| dinov2-v2.pdf | 17.2 | 11% | 4% | 1% | - | 2% | 9% | **41%** | 20% | 5% | 2% | 2% | 2% |
| dino-iccv2021.pdf | 31.1 | 11% | 4% | 1% | - | 1% | 15% | **32%** | 22% | 6% | 5% | 1% | 2% |
| irs-1040-2025.pdf | 74.5 | 22% | 6% | 1% | 1% | 8% | 2% | 10% | **31%** | 13% | 1% | 1% | 5% |
| uscis-i9.pdf | 43.8 | **40%** | 5% | 1% | - | 9% | 3% | 5% | 16% | 17% | - | 1% | 3% |
| jp-constitution-vertical.pdf | 10.1 | 11% | 10% | 1% | - | 2% | 4% | **59%** | - | 6% | 1% | - | 5% |
| nist-handbook.pdf (p1-24) | 3.1 | 25% | 7% | 2% | - | 1% | 9% | 17% | 11% | 13% | 5% | 2% | 7% |
| tempo-paired.pdf | 8.7 | 26% | 3% | 1% | 1% | 1% | 3% | 7% | 24% | **26%** | 2% | - | 6% |
| nasa-eclipse.pdf | 5.7 | 25% | 4% | 1% | - | 1% | 5% | 19% | 23% | 14% | 2% | 1% | 4% |

- "PDFium render" is 0% everywhere except tempo-paired (3%, counted in "rest").
- "PDFium other" covers opening the document, flattening and annotations.
- "glyph post-proc" covers the Python passes in `_characters`: `_visible_glyphs`, hyphens, ligature clusters and math
  encoding.
- "layout" includes `_reading_order.clean_glyphs` and the panel/curve stages run inside `_analyze`.
- PDFium in total is 16-20% on kdi, ipcc, dinov2 and dino, 24-27% on boe, samsung and jp-constitution, 31-35% on
  nist, tempo and nasa-eclipse, and 38-55% on the two forms.

### 3.2 Shares of `analyze_pdf` (text only)

| Document | ms/page | PDFium parse | PDFium text page | char reads (C) | glyph post-proc | layout | visibility probes | repair stages | reload probes | rest |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| kdi-outlook.pdf | 5.0 | 34% | 9% | 2% | 8% | 20% | 13% | 5% | 6% | 4% |
| ipcc-synthesis.pdf | 28.9 | 11% | 4% | 1% | 6% | **59%** | 7% | 3% | 4% | 3% |
| boe-stability.pdf | 5.1 | 15% | 9% | 3% | 13% | 26% | 13% | 5% | 10% | 7% |
| samsung-korean.pdf | 11.8 | 19% | 6% | 2% | 5% | 39% | 9% | 4% | 5% | 11% |
| dinov2-v2.pdf | 12.3 | 10% | 6% | 2% | 10% | **53%** | 6% | 4% | 6% | 4% |
| dino-iccv2021.pdf | 34.2 | 10% | 3% | 1% | 12% | **51%** | 7% | 7% | 4% | 5% |
| irs-1040-2025.pdf | 47.1 | 31% | 9% | 1% | 3% | 18% | 14% | 3% | 3% | 19% |
| uscis-i9.pdf | 33.0 | 36% | 5% | 1% | 3% | 11% | 23% | 1% | 2% | 17% |
| jp-constitution-vertical.pdf | 10.0 | 12% | 9% | 2% | 4% | **62%** | 4% | 1% | 2% | 3% |
| nist-handbook.pdf (p1-24) | 2.2 | 21% | 9% | 3% | 11% | 26% | 8% | 7% | 7% | 8% |
| tempo-paired.pdf | 7.8 | 22% | 4% | 1% | 4% | 20% | **32%** | 4% | 3% | 10% |
| nasa-eclipse.pdf | 2.9 | 14% | 5% | 1% | 7% | 39% | 15% | 5% | 5% | 8% |

"rest" includes PDFium open/flatten/annotations (11-12% on the two forms), renders (4% on tempo-paired) and the
`analyze_page` glue.

### 3.3 Stage costs on the three profiled documents and `analyze_pdf` on ipcc-synthesis

The three profiled documents are kdi-outlook (dense Korean report), dinov2-v2 (two-column paper with math) and
irs-1040-2025 (form). Values are exclusive milliseconds per page, with the share of total time in parentheses.

| Stage | file:line | KDI extract | DINOv2 extract | IRS 1040 extract | IPCC analyze_pdf |
|---|---|---:|---:|---:|---:|
| `_reading_order._clean_nearby` | _reading_order.py:110 | 0.01 (0%) | **5.38 (31%)** | - | **10.59 (37%)** |
| `_native_visibility._covers` + `_rectangle` | _native_visibility.py:108, :62 | **6.11 (22%)** | 0.22 (1%) | 8.05 (11%) | 0.04 (0%) |
| `_native_visibility._covered_glyphs` | _native_visibility.py:301 | **4.85 (18%)** | 0.01 (0%) | 0.02 (0%) | 0.16 (1%) |
| `_table_backgrounds.filter_edges` | _table_backgrounds.py:9 | **3.62 (13%)** | 0.11 (1%) | 5.40 (7%) | - |
| `_native_curved_lines.find` | _native_curved_lines.py:10 | 0.04 (0%) | 0.21 (1%) | 0.81 (1%) | 2.40 (8%) |
| `_native_overprints.candidates` | _native_overprints.py:40 | 0.29 (1%) | 0.70 (4%) | 1.58 (2%) | 1.62 (6%) |
| `_native_plot_panels.markers` | _native_plot_panels.py:10 | 0.11 (0%) | 0.25 (1%) | 0.46 (1%) | 0.94 (3%) |
| `_native_panels.panel_layout` | _native_panels.py:55 | - | 0.00 | 1.59 (2%) | 1.07 (4%) |
| `_native_grid_words.rejector` | _native_grid_words.py | 0.42 (2%) | 0.21 (1%) | 3.44 (5%) | - |
| `paper_columnfix._visible_glyphs` | paper_columnfix.py:569 | 0.13 (1%) | 0.43 (3%) | 0.58 (1%) | 0.67 (2%) |
| `_native_hyphens.restore` | _native_hyphens.py:13 | 0.07 (0%) | 0.46 (3%) | 0.22 (0%) | 0.34 (1%) |
| `_native_text_clusters.prepare` | _native_text_clusters.py:25 | 0.04 (0%) | 0.31 (2%) | 0.21 (0%) | 0.38 (1%) |
| `_native_math_encoding.restore` | _native_math_encoding.py:84 | 0.09 (0%) | 0.22 (1%) | 0.27 (0%) | 0.26 (1%) |
| `_native_inline_scripts.repair` | _native_inline_scripts.py | 0.08 | 0.05 | 0.17 | 0.30 (1%) |
| `_native_code.preserve` | _native_code.py | 0.03 | 0.15 (1%) | 0.24 | 0.38 (1%) |
| `_native_paragraphs.repair` | _native_paragraphs.py | 0.06 | 0.21 (1%) | 0.16 | 0.27 (1%) |
| `_native_math_structure.repair`, `_native_math_overlays.repair`, `_native_ruby.order_lines`, `_form_diagnostics.layout_result` | | ≤0.03 | ≤0.01 | ≤0.03 | ≤0.04 |
| visibility crop renders (Python + `FPDF_RenderPageBitmap`) | _native_visibility.py:216 | - | - | - | 0.19 (1%) |

cProfile, top functions by cumulative time (cProfile overhead inflates the Python share):

| Document | cumulative (self) | function |
|---|---|---|
| KDI extract (10.2 s under cProfile) | 49% (0%) | `filter_glyphs` _native_visibility.py:380 |
| | 46% (9%) | `_covered_glyphs` _native_visibility.py:301 |
| | 35% (0%) | `page_tables` extraction.py:1051 → `find_tables` extraction.py:444 |
| | 25% (4%) | `_covers` _native_visibility.py:108 |
| | 19% (12%) | `_rectangle` _native_visibility.py:62 (55,662 calls) |
| | 12% (3%) | `filter_edges` _table_backgrounds.py:9 (`_segments` tables.py:97: 23,528 calls) |
| | 8% (8%) | `get_page` _pdfium/_helpers/document.py:397 (`FPDF_LoadPage`) |
| DINOv2 extract (1.39 s) | 52% (1%) | `clean_glyphs` _reading_order.py:85 |
| | 50% (18%) | `_clean_nearby` _reading_order.py:110; its generator at :117 has 9% self time over 875,510 calls |
| | 18% (0%) | `page_tables` extraction.py:1051 |
| | 9% (0%) | `filter_glyphs` _native_visibility.py:380, of which `candidates` _native_overprints.py:40 is 8.5% |
| IRS 1040 extract (0.24 s) | 41% (0%) | `find_tables` extraction.py:444 |
| | 22% (0%) | `PageLoader.load` paper_columnfix.py:1590, of which `_flatten` :1606 is 17% |
| | 16% (0%) | `filter_glyphs` _native_visibility.py:380 |
| | 9% (9%) | `get_page` _pdfium/_helpers/document.py:397 |
| IPCC analyze_pdf (19.95 s) | 53% (1%) | `clean_glyphs` _reading_order.py:85; `_clean_nearby` :110 52% (19%) |
| | 12% (3%) | `find` _native_curved_lines.py:10 |
| | 10% (1%) | `candidates` _native_overprints.py:40 (268 calls for 186 pages) |
| | 5% (0%) | `markers` _native_plot_panels.py:10 (453 calls) |
| | 10% (0%) | `needs_geometry` _native_visibility.py:22 (the re-evaluated `candidates`/`markers` scans) |

### 3.4 Page loads, text pages and renders per page

`extract()` with tables on loads every page once with full parsing. It never makes a text-only load, so it never
reloads. The exception is AcroForm pages whose widget appearances may add text: `PageLoader` loads them 4 times
(original, flattened copy, flattened copy reloaded for the character comparison, final flattened load;
paper_columnfix.py:1590-1631). It also builds 3 text pages for them (2 in `_visible_characters`).

| Document | API | page loads | per page | pages loaded more than once, with reasons | extra text page builds (beyond 1/page) | renders: count (megapixels) |
|---|---|---:|---:|---|---|---|
| kdi-outlook | extract | 181 | 1.00 | 0 | 141 in `_covered_glyphs` | 0 |
| kdi-outlook | analyze_pdf | 196 | 1.08 | 15: <100 glyphs 10, three text starts 5 | 10 | 0 |
| ipcc-synthesis | extract | 186 | 1.00 | 0 | 16 `_covered_glyphs`, 1 `_quarter`, 2 other | 47 crops (0.48) |
| ipcc-synthesis | analyze_pdf | 274 | **1.47** | **88**: footer-first hint 54, <100 glyphs 17, plot markers 11, overprint candidates 1, three text starts 5 | 16 | 47 crops (0.48) |
| boe-stability | analyze_pdf | 114 | 1.14 | 14: plot markers 7, footer-first 3, three starts 3, overprint 1 | 1 | 3 (0.27) |
| samsung-korean | analyze_pdf | 136 | **1.64** | **53**: three text starts 52, <100 glyphs 1 | 0 | 0 |
| dinov2-v2 | analyze_pdf | 36 | 1.12 | 4: three text starts 4 | 0 | 0 |
| dino-iccv2021 | analyze_pdf | 21 | **1.91** | 10: three text starts 9, math geometry 1 | 0 | 8 text-object bitmaps + 1 crop |
| irs-1040-2025 | extract | 8 | 4.00 | 2 (flatten: 4 loads/page) | 4 in `_visible_characters` | 0 |
| uscis-i9 | extract | 10 | 2.50 | 2 (flatten) | 4 in `_visible_characters`, 1 `_covered_glyphs` | 0 |
| jp-constitution-vertical | extract | 16 | 1.00 | 0 | **32 in `_native_geometry._quarter`** (2/page), 2 `_content_order` | 0 |
| nist-handbook (p1-24) | analyze_pdf | 34 | 1.42 | 10: <100 glyphs 10 | 0 | 0 |
| tempo-paired | analyze_pdf | 41 | **1.71** | 17: <100 glyphs 10, footer-first 4, three starts 2, overprint 1 | 4 | 23 crops (0.07) |
| nasa-eclipse | analyze_pdf | 69 | 1.47 | 22: footer-first 15, <100 glyphs 6, three starts 1 | 4 | 0 |

The reload reasons come from `_native_visibility.needs_geometry` (_native_visibility.py:22-56). Every condition except
"three text starts" and "math geometry" depends only on the glyphs. Yet `analyze_pdf` tests them only after analyzing
the text-only page (paper_columnfix.py:1737-1742), so 83 of the 88 ipcc reloads, 21 of 22 on nasa-eclipse and 15 of
17 on tempo analyze the page twice for nothing. `extract_page` already tests these conditions first
(extraction.py:1113).

`extract(tables=False)` uses the four text-only reload sites in `extract_page` (extraction.py:1113, 1120, 1136, 1149).
See 3.5.

Renders outside OCR are rare and small: at most 47 crop renders per document (0.5 MP in total). Visibility probe time
is the Python object walks and per-glyph loops, not rendering.

### 3.5 `extract(tables=False)` reloads

This is the text-only path of `extract_page`: an initial text-only load, then four reload sites, at
extraction.py:1113 (`needs_geometry` before layout), 1120 (OCR image probe), 1136 (`needs_geometry` after layout)
and 1149 (math geometry). Page glyphs are reused across a reload through the page memo, but layout runs again after
the 1136 reload.

| Document | pages | page loads, OCR off / default | reloads before layout (1113) | OCR image reloads (1120, default only) | reloads after layout (1136) |
|---|---:|---:|---:|---:|---:|
| kdi-outlook | 181 | 196 / 196 | 10 (<100 glyphs) | 0 | 5 (three text starts) |
| ipcc-synthesis | 186 | 274 / 274 | 83 (footer-first 54, <100 glyphs 17, plot markers 11, overprint 1) | 0 | 5 |
| boe-stability | 100 | 114 / 117 | 11 | 3 | 3 |
| samsung-korean | 83 | 136 / 140 | 1 | 4 | **52** |
| dinov2-v2 | 32 | 36 / 39 | 0 | 3 | 4 |
| dino-iccv2021 | 11 | 21 / 21 | 0 | 0 | **10** (10 of 11 pages) |
| irs-1040-2025 | 2 | 10 / 10 | 0 (4 flatten loads) | 0 | 1 reload = 2 parses |
| uscis-i9 | 4 | 13 / 13 | 0 (4 flatten loads) | 0 | 2 reloads = 3 parses |
| jp-constitution-vertical | 16 | 17 / 17 | 1 | 0 | 0 |
| nist-handbook (p1-24) | 24 | 34 / 36 | 10 | 2 | 0 |
| tempo-paired | 24 | 41 / 43 | 15 | 2 | 2 |
| nasa-eclipse | 47 | 69 / 77 | 21 | 8 | 1 |

The math-geometry site (1149) did not fire on this corpus. The post-layout "three text starts" reload is the one that
repeats layout work: 52 of 83 pages on samsung-korean and 10 of 11 on dino-iccv2021. Every page load of a flattened
form page costs 2 parses, because `PageLoader.load` (paper_columnfix.py:1590-1604) first loads the original page even
when it already knows (`self._flat[index]`) that it will return the flattened copy.

## 4. OCR=auto vs OCR=off where no OCR runs (step 3)

The same pages were run with OCR=auto and OCR=off: pages on which OCR=auto starts no OCR helper. That was verified
for every auto run (one process in the job). Text + tables, 5 interleaved rounds:

| Document (OCR-free pages) | Pages | off s | auto s | delta | paired delta, median [min, max] |
|---|---:|---:|---:|---:|---:|
| ipcc-synthesis.pdf | 181 | 4.368 | 4.630 | +0.262 s (+6.0%) | +4.9% [-10.8, +41.4] |
| kdi-outlook.pdf | 179 | 4.167 | 4.421 | +0.254 s (+6.1%) | +13.8% [-6.2, +31.8] |
| samsung-korean.pdf | 69 | 0.782 | 0.873 | +0.090 s (+11.5%) | +14.2% [-11.8, +15.1] |
| boe-stability.pdf | 90 | 0.426 | 0.489 | +0.063 s (+14.7%) | +7.4% [-1.2, +15.9] |
| dinov2-v2.pdf | 25 | 0.413 | 0.478 | +0.065 s (+15.7%) | +11.7% [-4.9, +25.4] |
| dino-iccv2021.pdf | 10 | 0.296 | 0.333 | +0.037 s (+12.4%) | +10.2% [-14.5, +35.0] |
| nist-handbook.pdf | 48 | 0.177 | 0.363 | +0.186 s (+105%) | +69.2% [+50.7, +120.3] |
| nasa-eclipse.pdf | 27 | 0.142 | 0.200 | +0.058 s (+40%) | +17.9% [-10.8, +46.9] |
| 7 small documents (forms, poster, vertical JP, slides) | 40 | 0.878 | 0.929 | +0.051 s (+5.8%) | per document between -6.6% and +36% |
| **Total** | 669 | **11.65** | **12.72** | **+1.07 s (+9.2%)** | |

Where the extra time goes (categories profile of the OCR=auto runs on the same pages):

| Document | `_ocr.needs_full_page` (image scan, _ocr.py:134 + `_ocr_objects.images` :20) | `_native_mapping.repair` (_native_mapping.py:223) |
|---|---:|---:|
| kdi-outlook | 196 ms (1.1 ms/page; Python ctypes walk of about 650 objects/page) | 5 ms |
| ipcc-synthesis | 100 ms | 61 ms + 12 extra text pages |
| nist-handbook | 77 ms (1.6 ms/page: image bounds plus Python glyph scans in `_uncovered_scan` :120) | 3 ms |
| samsung-korean | 45 ms | 8 ms |
| dinov2-v2 | 4 ms | 36 ms (1.45 ms/page) + **24 extra `FPDFText_LoadPage`** for 25 pages |
| dino-iccv2021 | 4 ms | 20 ms + 9 extra text pages |

`_native_mapping.repair` opens a second text page on every page whose text matches `[a-z][A-Z][a-z]` (camel-case
words such as "ImageNet") and then checks glyph widths through ctypes. `analyze_pdf` is unaffected by OCR mode.

On pages that do get OCR (nasa-geos, 5 OCR pages of 10, 11.9 s), time splits as follows:

- **65%** in helper processes (11 launches, 0.71 s each).
- 15% in `_ocr._recognition_input` (_ocr.py:483). This is raster rules (`_ocr_tables.raster_rules` with a Python row
  loop), layout hints and an 8 MP PNG encode.
- 13% in 300-dpi page renders (7.5 MP each).
- The rest in refinement steps.

Each helper launch starts `python _tesseract.py`, imports tesserocr and loads the models. The fixed cost of a launch
with a blank 64x32 image is **0.186 s** median for kor+eng and 0.160 s for eng. A real 2.1 MP region takes 0.236 s.
Interpreter start alone is 0.056 s and the tesserocr import 0.109 s. The survey counted 71 launches on nist-handbook,
45 on tempo-paired (42 page OCR, 3 native mapping), 26 on nasa-eclipse and 19 on boe-stability. Each launch also
starts a conhost.exe, because the helper is created with `CREATE_NO_WINDOW` (_process.py:89).

## 5. Optimization candidates (results must stay identical)

Ranked by measured share times breadth. "Verified" means a scratch variant (`.venv/perf-audit/variant_checks.py`) was
compared with the original function on corpus pages, and its timings were taken on the loaded machine.

| # | Target (file:line) | Measured cost | Proposed change | Why results stay identical | Expected gain | Risk |
|---|---|---|---|---|---|---|
| 1 | `_reading_order._clean_nearby` _reading_order.py:110-150, called from `clean_glyphs` :85 (paper_columnfix.py:1062) | 29% of ipcc extract, 37% of ipcc analyze, 31-41% dinov2, 23% dino. Slow path on 145/186, 31/32, 10/11 pages; the first collision is a ligature piece pair on 185 of 186 such pages | (a) Exact Python rewrite: one flat neighbour list, `len(near)` instead of `sum(...)` over 9 buckets (:115-122). (b) Better: port to `_native.c` next to `text_rows`/`lines`, calling the `SharedGlyphs` callback only for pairs within 0.3 pt | Same glyph order, neighbour order (dx outer, dy inner), budget (`len(near)` equals the bucket sum), tolerance and cell cap. In C, Python `round()` equals `rint()` (ties to even). **Verified (a): 0 mismatches on 286 slow-path pages (ipcc, dinov2, dino, samsung)** | (a) 1.8x on the stage (ipcc 1.41→0.80 s): -13% ipcc extract, -16% ipcc analyze. (b) Removes most of the stage: up to -29%/-37% on ipcc and -31% on dinov2 | Low |
| 2 | Visibility probe on full pages: `_covers` _native_visibility.py:108 with `_rectangle` :62; candidate loop in `_covered_glyphs` :319-341 | KDI: 22% + 18% of extract, 0 candidates. Whole visibility group: tempo 26%, uscis 17%, irs 13% | `_covers`: before reading segments of a 4/5-segment path, one `FPDFPageObj_GetBounds` call skips paths thinner than 2 pt (rule-like rectangles). Candidate loop: skip `FPDFText_GetCharBox` when no cover is painted after the glyph's object (`rank >= max(order)`); use a `c_void_p`-restype copy of `FPDFText_GetTextObject` instead of `ctypes.cast` per glyph; reuse the 4 `c_double` buffers. Then port both loops to the C core | Bounds contain the path points (fill-only paths), so with a 0.01 pt margin a skipped path would fail `box.width < 2` anyway. A cover qualifies only if `order > rank`. **Verified: `_covers` 0 mismatches on 6 docs (17,438 KDI paths skipped); candidates identical on 6 docs, including 106 real candidates on nasa-geos and 14 on tempo** | `_covers` 1.77x on KDI (1.11→0.63 s), candidate loop 2.7x on KDI (0.88→0.33 s), 2-6.7x elsewhere: about **-25% KDI extract** (more in C) | Low |
| 3 | `_table_backgrounds.filter_edges` _table_backgrounds.py:9 (called at extraction.py:471) | 13% of KDI extract, 7% irs | Before `_segments` on a 5-segment filled unstroked path, skip it if its bounds are under 30% of page width or height (0.01 pt margin) | Unstroked bounds equal the rectangle's extent, and the size test at :46-50 would reject it. **Verified: 0 mismatches on 5 docs; 23,524 of 23,528 KDI paths skipped** | 2.65x on the stage (0.50→0.19 s): about **-7% KDI** | Low |
| 4 | OCR helper per call: `_ocr_runtime.command` _ocr_runtime.py:35, `_tesseract.py`, `_process.run_bounded` _process.py:77 | 65% of OCR page time; fixed 0.186 s per launch; 19-71 launches per OCR document | A persistent helper per extraction call: keep `PyTessBaseAPI` per (language, OEM) and send framed requests over the existing bounded pipes inside the same job. Reset recognizer state between requests with `ClearAdaptiveClassifier()` and re-set PSM and variables | Same models, image bytes, PSM, DPI and variables. Tesseract adapts across images in one API instance, so state must be reset per request. Needs an OCR differential test on the corpus | Up to 0.19 s × launches (a request still pays pipe I/O and decoding): **-27% boe (19 launches, 13.2 s), -22% nasa-eclipse (26, 22.0 s), -21% tempo (45, 40.5 s), -20% dinov2 (14, 12.9 s), -19% nist p1-24 (29, 28.2 s), -10% samsung (9, 16.8 s)** | Medium |
| 5 | `analyze_pdf` reload order, paper_columnfix.py:1734-1742 | ipcc: 88/186 pages analyzed twice, 83 decidable before layout. nasa-eclipse 21/22, tempo 15/17 | Call `needs_geometry(page, glyphs, None, prepared=prepared)` before the first `analyze_page`, as `extract_page` does at extraction.py:1113. After layout, test only the layout-dependent conditions (math warning, three text starts) so `candidates`/`markers` do not run twice | When a layout-independent condition holds, the original always reloads and returns the full-page analysis; the text-only analysis is discarded and has no side effects. **Verified: `LayoutResult` and every line's `words` identical on 8 docs** | **-12% ipcc, -10% nasa-eclipse** (5 paired runs); others ±3% | Low |
| 6 | OCR=auto admission on pages without OCR: `_ocr.needs_full_page` _ocr.py:134, `_ocr_objects.images` :20; `_native_mapping.repair` _native_mapping.py:223-239 | +9.2% over 669 OCR-free pages; 1.1-1.6 ms/page image scan; 1.45 ms/page mapping on dinov2 with an extra text page on 24/25 pages | (a) Collect image handles and bounds in the C object walk that `ruling_edges` already makes (`_native.path_rules`), in page order, or in one shared C scan (see 7). (b) Run the mapping gate (`_INTERIOR` regex, :237) inside `_characters` while its text page is open, or keep the text page for the page's lifetime instead of rebuilding it at :239 | Same objects and order. The budget/limit semantics (`MAX_OBJECTS` 20,000) must be kept exactly. Same text page data | Most of the +9% on text documents; -4% on dinov2 auto from the text page alone | Low-medium |
| 7 | Several Python object walks per page: `_covers`, `render_safe` _native_overprints.py:11, `filter_edges`, `_filled_boxes` _native_panels.py:12, `images` _ocr_objects.py:20 | Together 20-50% on vector-heavy pages (KDI, forms, tempo) | One C-core scan per loaded page that returns per-object type, bounds, segment count, draw mode, fill alpha and the simple rectangles; every consumer applies its current predicate to that data | Each consumer keeps its predicate, order and limits; only the data source changes | Removes most of #2, #3, #6a and `_filled_boxes` (2-4% on ipcc/samsung) | Medium |
| 8 | Repeated admission scans: `source = ''.join(... for c in chars)` built separately at _native_overprints.py:44, _native_curved_lines.py:22 and _native_plot_panels.py:13; `candidates(prepared)` runs in `needs_geometry` (:32) and `filter_glyphs` (:385) | ipcc analyze: curved lines 8% + overprint candidates 6% + plot markers 3%; cProfile puts about 7% in the three generator joins | Memoize `source` and `{g.index: g}` per `chars`/`prepared` object (the memo dict is already passed around); build `source` with a list comprehension; memoize `candidates()`/`markers()` per `prepared` | Pure functions of the same objects | -5 to -10% ipcc analyze, -3 to -5% ipcc extract | Low |
| 9 | Text page rebuilt per probe: `_covered_glyphs` :319, `filter_glyphs` :394, `_native_geometry._quarter` _native_geometry.py:75, `_native_mapping.repair` :239, after `_characters` closes its own at paper_columnfix.py:566 | Text page build is 3-10% of time. Extra builds: KDI 141, jp-vertical 32 (2/page), dinov2 auto 24 | Keep the page's text page open in the page memo until the page closes, and pass it to the probes | The text page is derived from the same loaded page. The code already uses one text page across object (de)activation in `hidden`/`_differential` | 1-5% (KDI, jp-vertical, auto runs on papers) | Low |
| 10 | AcroForm flattening `PageLoader._flatten` paper_columnfix.py:1606-1622 and `load` :1590-1604 | 4 page parses and 3 text pages per form page on first load, and 2 parses for every later load of a flattened page; parse is 22-40% of irs/uscis time | (a) Return the verification page (the second `self._scratch[index]`, :1617) when `text_only` is False, instead of closing it and loading the same flattened page again at :1604. (b) When `self._flat[index]` is already True, load the scratch page directly instead of loading and closing the original first (:1592) | (a) Same document, same page, same parse mode. (b) The original page is closed unused in that branch | -5 to -10% on form pages | Low-medium |
| 11 | `merge_edges` tables.py:216 called repeatedly on the same lists: `find_cell_groups` :320, extraction.py:489, :493, `rejector` | 6.8 calls per page on KDI | Merge horizontal and vertical once per `find_tables` call and pass the results down | Pure function | 2-3% on vector-heavy pages | Low |
| 12 | `_native_math_encoding.restore` _native_math_encoding.py:84 (per-page font data read, encoding parse, `ImageFont` build in `ShapeVerifier`) | 8% on dino (2.5 ms/page) | Cache parsed encodings and templates per document, keyed by a hash of the font data | Same font bytes give the same parse | -5% on TeX papers | Low |
| 13 | Memory: `analyze_pdf` keeps every glyph via `TextLine._groups` (paper_columnfix.py:96-114) | ipcc: 43 MB of glyph objects, 120 MB RSS vs 65 MB for `extract`; grows by about 80 B per character | Store per-line glyph data compactly (index, char, box arrays) and build `words` from it, or offer a page iterator | `words`/`text`/boxes computed from the same values | -45% RSS on large text documents | Medium (object model) |

Not result-preserving, so not proposed: let `clean_glyphs` skip its slow path when the only same-cell collisions are
known ligature pieces. The slow path also removes near-duplicates in neighbouring cells, so this would change output
on rare pages.

API note: `Document[i].get_text()` (document.py:164, via `Page.extract` :158) calls `extract_page` with tables on.
It costs as much per page as `extract()`, not `analyze_pdf`. That is by design, because table cells are ordered into
the text, but users who compare it with PyMuPDF's `get_text()` should know.

## 6. Looked suspicious, measured cheap

- **Renders for visibility, overprint and math probes:** at most 47 crops per document (0.5 MP); `FPDF_RenderPageBitmap`
  is at most 0.3% of time outside OCR. Their cost is the object walks around them (#2, #7), not the pixels.
- **C-core char reads** (`_native.characters`): 0.4-3%. Path reads (`_native.path_rules`) 0-1.4%, including the
  second `ruling_edges` call for two-column pages at extraction.py:1219.
- **`needs_geometry` itself:** at most 1%. Its cost is the reload it triggers (#5).
- **`_appearance_may_add_text` annotation probe:** under 1%, except the flatten path on forms (#10). XFA checks
  (`full_xfa`, `page_full_xfa`): about 0.
- **Lazy imports inside the first call:** 15-25 ms once per process (20-39 modules). That is 15% of a 2-page form
  and negligible otherwise. `import sailing_pdf` takes 83-86 ms and is excluded from speed.py timing.
- **Glyph post-processing passes** `_native_hyphens.restore`, `_native_text_clusters.prepare` and `_visible_glyphs`:
  0.2-3% each.
- **Post-layout repair stages** (inline scripts, math overlays, math structure with its bar probe, code, paragraphs,
  form diagnostics): at most 1.3% each.
- **OCR mode on `analyze_pdf`:** no effect (paired -2.9% / +4.6%, noise).
- **Python heap:** median per-page transient peak 0.35-0.73 MB; `extract()` results 5 MB for 186 pages. Except for
  #13, memory is the interpreter, PDFium and the OCR helpers.
- **Text-only parsing reloads in `extract()` with tables on:** none. Every page is loaded once with paths, because
  table detection needs them.

## 7. Limitations

- The machine was loaded: run-to-run spread median 12%, p90 24%, max 53%. The variant timings in section 5 come from
  a later, more loaded period (ipcc `analyze_pdf` 5-7 s instead of 3.7 s). Use their ratios, not their seconds.
- `workers=1` only. The README's `workers=8` figure was not measured.
- The OCR helper saving (#4) and the C-port gains (#1b, #2, #7) are estimates from measured per-launch and per-stage
  costs; they were not implemented. Variants #1a, #2, #3 and #5 were run against the originals on corpus pages, not
  through the test suite, which this audit did not run.
- tracemalloc sees only Python allocations, not PDFium's native heap; RSS covers both.
- PyMuPDF `find_tables()` and sailing_pdf table detection find different table sets, so the text + tables timing
  compares the two default pipelines, not equal output.

## Reproduce

Run from `.venv/perf-audit/`:

- `bench_driver.py OUT.jsonl 3 all`: speed runs.
- `bench_driver.py OUT.jsonl 5 ocrprobe`: OCR A/B.
- `run_profiles.py`: category profiles, cProfile, tracemalloc, conservation and OCR launch cost.
- `run_text_only_profiles.py`: `extract(tables=False)` profiles.
- `variant_checks.py clean|covered|covers|edges|analyze PDF...`: exactness and speed of candidates 1, 2, 3 and 5.
- `consolidate.py`: rebuilds the JSON.
- `manifest.py`: snapshot provenance.
