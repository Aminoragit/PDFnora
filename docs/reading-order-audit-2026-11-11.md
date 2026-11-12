# Reading-order audit: sailing_pdf 0.5.0 (2026-11-11)

Measurement only. No file under `sailing_pdf/`, `tests/`, `benchmarks/` or `.github/` was changed.
Machine-readable data: [reading-order-audit-2026-11-11.json](reading-order-audit-2026-11-11.json)
(per-page scores for three engines, the region references, the corpus scans and the cases below).

## 1. Result in brief

Measured facts:

- On 21 reference pages from 9 documents, sailing_pdf puts 98.2% of required region pairs in order
  (page average), against 95.2% for PyMuPDF `get_text("blocks", sort=True)` and 89.1% for stock PDFium
  text order. Word-level order (LCS) is 0.952, 0.944 and 0.914.
- sailing_pdf is exact or near exact on two-column papers (3 pages), the vertical Japanese page and
  10 of 11 PPTX-paired slides. It loses on chart grids, a poster, a tax form and a three-region
  report spread. On the poster and the form, stock PDFium content order scores higher than sailing_pdf
  (word LCS 0.866 vs 0.613 and 0.991 vs 0.826).
- One defect is widespread: fragments of one visual row are emitted in y-centre order, so the right
  part of a row can come first. An automatic scan finds this on 338 of 776 horizontal-text pages (43.6%).
- No native text was lost or duplicated in a way the checks could attribute to ordering. All
  `conservation.py` "repeated" characters are OCR text or LaTeX-style markup added by the math and
  inline-script repairs. Every page with "lost" characters carries a removal or repair warning
  (overprints, occluded copies, glyph-mapping and math fixes); the one page traced in detail
  (ipcc-synthesis p38) is a correct removal of hidden duplicate labels.

Judgment: the column engine (paper-columnfix) is reliable for prose. The remaining errors come from
pages whose structure is not prose columns (figure grids, posters, forms, sidebars) and from one
sort key used everywhere.

## 2. Code and data under test

| item | value |
|---|---|
| commit | `3983b65` (HEAD). Concurrent edits existed in `__main__.py`, `_isolated.py`, `_native.c`, `_worker.py`, `extraction.py` (worker code after line 1339 only). `paper_columnfix.py`, `_human_order.py`, `_reading_order.py` and the compiled `_native.pyd` matched HEAD at start and end (hashes in the JSON). `extraction.py` line numbers below are HEAD lines. |
| sailing_pdf | 0.5.0, bundled sailing-pdfium 156.0.8076.0, native core on, default `Settings()` (`ocr="auto"`, `ocr_languages="kor+eng"`) |
| baselines | PyMuPDF 1.28.2 `page.get_text("blocks", sort=True)` (words regrouped by that block order); stock pypdfium2 5.14.0 (PDFium 156.0.8076.0) text-page character order |
| corpus | `.venv/web-real-corpus`, all 20 files match their pinned SHA-256 |
| compute | about 20 minutes in total (benchmarks, two corpus scans, scoring) |

## 3. Method

References. For every page I rendered the page with a point grid, looked at it, and drew regions
(title, author lines, columns, captions, footnotes, chart panels, form rows, poster panels). Each
region has a rank. Equal ranks are unordered; rank-less regions are free (page furniture, pictures).
Where two readings are defensible (poster row-major vs column-major, a table beside its note), the
reference keeps only the precedences both readings share, as `pdf-completion-contract.md` section 6
asks. For `tempo-paired.pdf` the regions are the PPTX shapes (EMU/12700 + 36 pt, the slide is centred
unscaled on the letter page); the slide order is my top-to-bottom, left-to-right reading of the shapes.

Scores, all per engine and page:

| score | definition |
|---|---|
| region agreement | Kendall-style: required region pairs whose median word positions are in order / required pairs present |
| word-pair agreement | share of word pairs (a in A, b in B, A required before B) emitted in order |
| line LCS | LCS of the engine's sequence of reference lines against the reference line sequence / reference lines (the token-per-line idea of `benchmarks/reading_order.py`) |
| word LCS | LCS of the engine's words against the same words re-sorted into reference order / words |
| completeness | non-space NFKC character multisets vs stock PDFium (and vs the PPTX text for slides), reported apart from order |

Each engine is scored on its own words, so tokenization and missing text do not move the order
scores. Lines are geometric rows inside a region (columns right to left for vertical text). Figure,
chart and equation internals are mostly marked "internal free" and are scored only at region level.

## 4. Headline scores

Page averages (macro). Region pair totals are dominated by the poster (467 of 880 pairs), so per-page
means are the fairer summary; totals are in the JSON.

| pages | sailing_pdf: region / word-pair / line LCS / word LCS | PyMuPDF sort=True | stock PDFium |
|---|---|---|---|
| all 21 | 0.982 / 0.987 / 0.941 / 0.952 | 0.952 / 0.964 / 0.918 / 0.944 | 0.891 / 0.902 / 0.887 / 0.914 |
| 10 non-slide pages | 0.979 / 0.977 / 0.877 / 0.913 | 0.899 / 0.924 / 0.827 / 0.883 | 0.930 / 0.968 / 0.852 / 0.875 |
| 3 two-column papers | 1.000 / 1.000 / 1.000 / 0.982 | 0.823 / 0.862 / 0.798 / 0.816 | 1.000 / 1.000 / 1.000 / 0.998 |
| 11 slides (PPTX) | 0.985 / 0.996 / 1.000 / 0.988 | 1.000 / 1.000 / 1.000 / 0.999 | 0.856 / 0.842 / 0.918 / 0.949 |
| 4 report pages | 0.972 / 0.976 / 0.872 / 0.935 | 0.956 / 0.957 / 0.911 / 0.959 | 0.850 / 0.935 / 0.862 / 0.927 |
| 1 poster | 0.904 / 0.911 / 0.537 / 0.613 | 0.895 / 0.910 / 0.591 / 0.683 | 0.904 / 0.940 / 0.839 / 0.866 |
| 1 form (Income section) | 1.000 / 0.958 / 0.744 / 0.826 | 1.000 / 1.000 / 0.744 / 0.948 | 1.000 / 1.000 / 0.949 / 0.991 |
| 1 vertical Japanese | 1.000 / 1.000 / 1.000 / 1.000 | 0.800 / 0.918 / 0.900 / 0.915 | 1.000 / 1.000 / 0.288 / 0.186 |

Pages with every required region pair right: sailing_pdf 16/21, PyMuPDF 13/21, PDFium 15/21. Pages
with word LCS ≥ 0.99: 11, 12 and 14. Extra region switches (interleaving) summed over all pages:
237, 136 and 27.

Synthetic benchmark (`benchmarks/reading_order.py`, LCS of line tokens):

| engine | in order | shuffled |
|---|---|---|
| sailing_pdf | 1.0000 | 1.0000 |
| PDFium (content order, bundled engine) | 0.9965 | 0.2303 |
| PyMuPDF get_text() | 0.9965 | 0.2303 |
| PyMuPDF get_text(sort=True) | 0.5493 | 0.5493 |

## 5. Per-page scores

Cells: region pairs in order / word-pair agreement / line LCS / word LCS.

| page | layout | sailing kind / strategy | sailing_pdf | PyMuPDF sort=True | stock PDFium |
|---|---|---|---|---|---|
| dino-iccv2021 p1 | paper title page | two_column / paper-columnfix | 36/36 / 1.000 / 1.000 / 0.979 | 34/36 / 0.901 / 0.820 / 0.835 | 36/36 / 1.000 / 1.000 / 0.998 |
| dino-iccv2021 p3 | two columns, algorithm, equations | two_column / paper-columnfix | 66/66 / 1.000 / 1.000 / 1.000 | 44/66 / 0.787 / 0.768 / 0.771 | 66/66 / 1.000 / 1.000 / 0.998 |
| dino-iccv2021 p5 | two columns, booktabs table | two_column / paper-columnfix | 28/28 / 1.000 / 1.000 / 0.967 | 24/28 / 0.898 / 0.804 / 0.843 | 28/28 / 1.000 / 1.000 / 1.000 |
| kdi-outlook p19 | Korean prose + 2×2 charts | single_column / paper-columnfix | 73/76 / 0.957 / 0.909 / 0.959 | 74/76 / 0.948 / 1.000 / 1.000 | 76/76 / 1.000 / 1.000 / 1.000 |
| boe-stability p5 | contents page | single_column / paper-columnfix | 1/1 / 1.000 / 1.000 / 0.968 | 1/1 / 1.000 / 1.000 / 1.000 | 1/1 / 1.000 / 1.000 / 1.000 |
| samsung-korean p12 | sidebar, body, org chart, table | two_column / paper-columnfix | 14/15 / 0.986 / 0.862 / 0.959 | 13/15 / 0.914 / 0.862 / 0.959 | 12/15 / 0.976 / 0.759 / 0.934 |
| ipcc-synthesis p33 | infographic, panels a–d | single_column / paper-columnfix | 131/132 / 0.963 / 0.719 / 0.854 | 130/132 / 0.967 / 0.781 / 0.877 | 79/132 / 0.762 / 0.688 / 0.775 |
| irs-1040-2025 p1 | form, Income section | two_column / thr-hierarchical-1 | 1/1 / 0.958 / 0.744 / 0.826 | 1/1 / 1.000 / 0.744 / 0.948 | 1/1 / 1.000 / 0.949 / 0.991 |
| cern-poster p1 | A0 poster | regional / thr-hierarchical-1 | 422/467 / 0.911 / 0.537 / 0.613 | 418/467 / 0.910 / 0.591 / 0.683 | 422/467 / 0.940 / 0.839 / 0.866 |
| jp-constitution-vertical p2 | vertical, three tiers | native_vertical_cjk / paper-columnfix | 15/15 / 1.000 / 1.000 / 1.000 | 12/15 / 0.918 / 0.900 / 0.915 | 15/15 / 1.000 / 0.288 / 0.186 |
| tempo-paired p2, 5, 8, 13, 14, 22, 23 | slides | single_column / paper-columnfix (p2, p13: hybrid_ocr / thr-hierarchical-1) | all 1.000 | all 1.000 | p8: 1/1 / 1.000 / 0.909 / 0.963; p22: 5/5 / 0.991 / 0.938 / 0.990; others 1.000 |
| tempo-paired p7 | slide, raster plots + table | hybrid_ocr / thr-hierarchical-1 | 5/6 / 0.960 / 1.000 / 0.889 | 3/3 / 1.000 / 1.000 / 1.000 | 2/3 / 0.343 / 1.000 / 1.000 |
| tempo-paired p9 | slide, chart + captions | single_column / paper-columnfix | 6/6 / 1.000 / 1.000 / 0.981 | 6/6 / 1.000 / 1.000 / 1.000 | 6/6 / 1.000 / 1.000 / 1.000 |
| tempo-paired p17 | slide, table + note + bullets | single_column / paper-columnfix | 5/5 / 1.000 / 1.000 / 1.000 | 5/5 / 1.000 / 1.000 / 1.000 | 1/5 / 0.627 / 0.545 / 0.731 |
| tempo-paired p21 | slide, map labels + text | single_column / paper-columnfix | 11/11 / 1.000 / 1.000 / 1.000 | 11/11 / 1.000 / 1.000 / 0.985 | 6/11 / 0.303 / 0.706 / 0.754 |

On tempo p7 only sailing_pdf has words in the raster plots (OCR), so it alone is scored on the
plot regions. Against the PPTX text of the ranked shapes, sailing_pdf misses no character on any of
the 11 slides (PyMuPDF and stock PDFium miss 1 on p17), and its character-level LCS against the PPTX
text in reference order is at least 0.995 on every slide (stock PDFium: 0.800 on p21, 0.819 on p17).

## 6. Defects, ranked

The [November 12 re-audit](reading-order-reaudit-2026-11-12.md) records fixes
for defects 2–8, current measurements and residual limitations. This section
describes the original observations.

Ranked by severity × how often the layout occurs. "Measured" lines are observations; "Suspected
cause" lines are hypotheses from code reading plus the minimized traces (no library code was changed
to confirm them).

| # | defect | severity | seen on | fix class |
|---|---|---|---|---|
| 1 | Row fragments ordered by y-centre, not left to right | meaning-breaking in tables and contents rows; cosmetic in headers | 338/776 pages by scan; boe p5, dino p5, kdi p19 traced | small change, broad effect |
| 2 | Side-by-side charts on single_column pages read row by row | meaning-breaking for figure text | kdi p19, ipcc p33 | design change |
| 3 | Poster lines merged across narrow panel gutters | meaning-breaking | cern-poster | design change (or risky threshold change) |
| 4 | Sidebar + body + panel page read as two columns | meaning-breaking | samsung p12 (same template p19) | design change |
| 5 | Form rows: right halves first, margin notes merged into items | meaning-breaking for the form | irs-1040 p1 | design change |
| 6 | Sub/superscripts on larger-than-body lines detached | moderate | dino p1, tempo p9 | small to medium |
| 7 | THR x-cut splits OCR'd figure text; footer inside figure | moderate | tempo p7 | design change |
| 8 | OCR noise from decorative banners before the slide title | extra text, not order | tempo 6 of 12 hybrid pages | medium, OCR admission |

### 6.1 Row fragments emitted in y-centre order

Measured:

| document, page | expected | actual (block) |
|---|---|---|
| boe-stability p5 | `Bank of England … Page 4` | `Page 4 Bank of England` (0) |
| boe-stability p5 | `4: In focus – Contributing to sustainable growth 44` | `44 In focus – Contributing to sustainable growth 4:` (7) |
| boe-stability p5 | `Financial Stability Report Summary 6` | `6 Financial Stability Report Summary` (2) |
| dino-iccv2021 p5 | `SCLR [11] RN50 23 1237 69.1 60.7` | `RN50 23 1237 69.1 60.7 SCLR [11]` (6) |
| dino-iccv2021 p5 | `Method Arch. Param. im/s Linear k-NN` | `Param. im/s Linear k-NN Method Arch.` (5) |
| kdi-outlook p19 | `국내 주요 시장금리` then `실질구매력과 실질임금 증가율 추이` | reversed in one block (3) |

Diagnostics: single_column or two_column, paper-columnfix, no warnings. The traced fragments have
centres 45.961 vs 46.107 (BoE header), 205.694 / 205.712 / 205.739 (Table 2 row, bracket descent),
198.994 vs 199.033 (KDI titles); the BoE contents rows tie to three decimals and still invert.
The pure-Python path (`SAILING_PDF_PURE_PYTHON=1`) gives the same output.

Frequency (scan of sailing words, all corpus pages with horizontal text): 338 of 776 pages have at
least one same-row backward jump inside a block, 1,291 jumps in total. 680 of the jumps (270 pages)
have a centre offset below 0.5 pt, the tie-break signature. 99 of boe-stability's 100 pages show it
in the running header. The detector also counts some right-before-left emissions from other causes
(defect 4), so treat 338 as an upper bound for this mechanism and 270 as a closer estimate.

Suspected cause: `_get_lines` splits a visual row into fragments at gaps above
`max(20, 4.7 × glyph width)` (`paper_columnfix.py:737`) and then sorts all fragments by
`(line.y, x0)` (`paper_columnfix.py:764-766`); `paragraph_blocks` sorts again by `(line.y, x0)`
(`paper_columnfix.py:849`). The native core mirrors both (`_native.c` `lines()` HEAD:1121,
`paragraph_blocks()` HEAD:1619). A centre difference of a few hundredths of a point, from brackets,
descenders or another font, outranks x.

Fix class: small. Sort fragments of one `_text_rows` row by x (carry the row index into the key, or
group lines whose vertical overlap is at least half the smaller height before sorting by `x0`), in
Python and C. By the scan the change touches roughly 35–44% of corpus pages, so it needs the test
suite and a rerun of this audit.

### 6.2 Side-by-side charts on single_column pages read row by row

Measured on kdi-outlook p19 (single_column, paper-columnfix, no warnings): the two upper charts are
interleaved row by row. Block 5 is `4 5 예금은행 실질구매력 대출금리 3 4`: the legend "예금은행
대출금리" of the left chart is split by the legend "실질구매력" of the right chart. Only 42.2% of word
pairs put the left chart before the right one (41.7% for the lower pair). Stock PDFium content order
scores 76/76 region pairs and word LCS 1.000 on this page. On ipcc-synthesis p33 block 4 joins the
panel-a legend with both chart titles (`risk is the potential for adverse consequences Global surface
temperature change Global Reasons for Concern (RFCs) …`), and the confidence-dot glyphs come after the
page number as blocks 23–36. Line LCS is 0.719 with 96 extra region switches.

Suspected cause: every column detector is gated on prose. `_column_split` (`paper_columnfix.py:777`)
needs at least 6 lines of at least 14 characters per side (`Settings`, lines 141–143);
`changing_columns` declines non-prose regions (`_reading_order.py:76`); `panel_layout` is only tried
for two_column and unsupported_layout pages (`paper_columnfix.py:1106-1108`); THR is not used for
native single-column pages without tables (`extraction.py` HEAD:1216). The page falls through to one
y-sorted column (`paper_columnfix.py:1374-1375`).

Frequency: single_column is 588 of 815 corpus pages; chart grids are common in kdi-outlook,
ipcc-synthesis and boe-stability. Not counted automatically.

Fix class: design change. Segment single-column pages that hold separated non-prose clusters
(whitespace XY cut over line boxes, or route them to THR) before paragraph assembly.

### 6.3 Poster: lines merged across panel gutters

Measured on cern-poster p1 (regional, thr-hierarchical-1, no warnings). Block 30 is `● In HL-LHC
(High Luminosity LHC); integrated ● Time resolution 8–10 ns for single layer.`: the first half belongs
to "Why the ME0 detector?", the second to "Mechanical design and Construction". Block 144 joins the
Acknowledgement and Bibliography lines (`… (DST), [1] CMS Collaboration, …`). No THR zone on the page
is a column: blocks 12–153 (142 blocks, from the last abstract line to the footer) share the single leaf
`root.band:1.band:1.band:1.band:1.band:1.band:1.band:1.band:1.leaf` and come out in visual-row order.
The row at y≈1011 has a 48.2 pt gutter and the row at y≈3090
a 45.8 pt gutter; the split threshold there is max(20, 4.7 × 13.34) = 62.7 pt. Scores: line LCS 0.537
and word LCS 0.613, against 0.839 and 0.866 for stock PDFium.

Suspected cause: the fragment split gap scales with glyph width (`paper_columnfix.py:737`,
`line_gap_factor` 4.7 at line 146), so at 22.5 pt type a 2-em gutter does not split the line. The
regional XY cut (`_reading_order.py:23-48`) and THR (`_human_order.py:207-300`) need whitespace that
no line crosses, and none is left.

Fix class: design change (detect gutters that align across many rows before merging fragments).
Lowering the factor is one line but can split justified or letter-spaced text everywhere.

### 6.4 Sidebar, body and panel read as two columns

Measured on samsung-korean p12 (two_column, split_x 547.2, paper-columnfix). The split falls between
the body and the org chart, so the green sidebar (x 57–227) and the body (x 302–540) share the left
column. Blocks 0–7 alternate: `추진체계 DX부문`, body, `Governance and`, body, `Major Progress`, body,
`추진체계 및 주요성과`, body; a body sentence reads `…재무적 성과에 | Governance and | 직결되는 …`.
The sidebar's navigation links also intrude into the goals table (2 intrusions).

Suspected cause: `_column_split` returns one split; `_two_column_blocks` (`paper_columnfix.py:878-918`)
assembles all lines left of it in one `paragraph_blocks` call, ordered by y and cut at type-size
changes. The multi-column path needs 6 rows of 3 wide lines (`_wide_rows`, `paper_columnfix.py:1307`;
`_prose_columns`, 1212), which a short sidebar does not supply.

Fix class: design change (column detection that admits sparse sidebars). The template repeats in
the Samsung report (pages 12 and 19 checked by eye; 47 of its 83 pages are two_column).

### 6.5 Form: row halves and margin notes

Measured on irs-1040-2025 p1 (two_column split 325.96, thr-hierarchical-1 via the forms rule,
warning `table_background_edges_ignored`):

| expected | actual |
|---|---|
| `2a Tax-exempt interest 2a` then `b Taxable interest 2b` | block 42 `b Taxable interest..... 2b b Ordinary dividends..... 3b`, block 43 `2 Line 3b b Taxable amount...... 4b`, then block 44 `Attach Sch. B 2a Tax-exempt interest... 2a if required. 3a Qualified dividends... 3a c Check if …` |
| one margin note `Attach Form(s) W-2 here. Also attach Forms W-2G and 1099-R if tax was withheld.` | 5 of blocks 24–29, two of them merged with line items: `W-2 here. Also c Tip income not reported on line 1a …`, `1099-R if tax e Taxable dependent care benefits … was withheld.` |

Blocks 42–49 share one THR leaf (`root.zone:10.band:1.band:1.band:1.band:1.band:1.band:1.band:1.leaf`);
block 44 is 93.6 pt tall, blocks 42/43 are 21.6 pt. Income-section word LCS 0.826 and 9 intrusions,
against 0.991 for stock PDFium.

Suspected cause: the forms rule (`extraction.py` HEAD:1217-1226) hands ColumnFix paragraphs to THR,
but the two-column paragraphs already merge left halves of several rows with the margin box
(`paper_columnfix.py:878-918`). THR `_rows` sorts a leaf by centre y, and its 1.8× height-ratio guard
(`_human_order.py:56`) keeps the tall merged block out of the short blocks' rows, so it sorts last.
THR can only permute blocks, and no permutation of these blocks is right.

Fix class: design change (on THR form pages, order lines or rule-bounded cells instead of ColumnFix
paragraphs).

### 6.6 Sub/superscripts detached on larger-than-body lines

Measured: dino-iccv2021 p1 author block reads `1,2 Mathilde Caron Hugo Touvron 2` (block 1),
`1 1 Ishan Misra Herve´Jegou 1 1` (2), `1,3` (3), and the affiliations read `1 2`, `∗ 3`, `Facebook AI
Research`, `Inria`, `Sorbonne University`, so the number-to-affiliation mapping is lost. Superscript
centres are 3.5 pt above the base (148.5 vs 152.0); the second line's superscripts land in the first
line's blocks. tempo-paired p9 reads `Hourly NO surface 2 concentration` (subscript 5.8 pt below
~14 pt bold text). Word LCS 0.979 and 0.981; region order is right on both pages.

Suspected cause: `_text_rows` row tolerance is
`max(0.1, min(1.8, t·0.5), min(4.5, t·0.38))` with `t` the page-median glyph height
(`paper_columnfix.py:673`), so on type larger than body text a script becomes its own row and its own
line, sorted before or after the base line (`paper_columnfix.py:849`). The inline-script repair
accepts only 1–4 alphanumerics (`_native_inline_scripts.py:14`), not `1,2` or `∗`; why the single `2`
on tempo p9 is not attached was not traced.

Fix class: small to medium (tolerance relative to the line's own type size, or attach script rows
to the overlapping base row; widen the script pattern).

### 6.7 THR figure x-cut on a hybrid-OCR slide

Measured on tempo-paired p7 (hybrid_ocr, thr-hierarchical-1). The picture holds two stacked raster
plots. Order: tick labels of both plots and the date footer `6/17/14` (blocks 11–14, zone
`root.zone:9.col:0`), then both plot titles (blocks 15, 17, `root.zone:9.col:1.col:0`), then the colour
bar labels. Top plot before bottom plot: 58.5% of word pairs in order.

Suspected cause: `order_elements.visit` cuts at the widest x whitespace gap before trying y gaps
whenever the x gap is at least max(5 pt, 0.8% of page width) (`_human_order.py:270-276` vs 284). The
y-axis tick column, and the footer in the same x range, becomes its own zone for both plots.

Fix class: design change in THR cut selection.

### 6.8 OCR noise from slide banners (content, not order)

Measured: on 6 of the 12 hybrid_ocr pages of tempo-paired (pages 3, 4, 6, 7, 15, 16) OCR blocks
appear inside the decorative title banner (y < 112 pt); 16 of these 23 blocks come before the first
native block (on page 7 that block is the title). Page 7 starts
with `1 | | | | | | |`, `^`, `TEMPO avaP ok ol`, `xc ee ee … 기 wal | | | | | | 16`; Hangul appears on
pages 3, 4 and 7 of this English deck (default `ocr_languages="kor+eng"`, `paper_columnfix.py:160`).
Source: OCR recovery (`extraction.py` HEAD:1164, `_ocr.py:538`), outside the ordering code.

## 7. Lost and duplicated text

`benchmarks/conservation.py` over the whole corpus (expected = sailing's own PDFium glyphs):

| document | pages | lost | repeated | OCR/hybrid characters on pages with a difference | repeated in native blocks |
|---|---|---|---|---|---|
| dino-iccv2021 | 11 | 2 | 155 | 0 | 155 (`{ } _ ^ \` math markup) |
| dinov2-v2 | 32 | 0 | 228 | 228 | 0 |
| eci-altona-documentation | 32 | 0 | 154 | 154 | 0 |
| tempo-paired | 24 | 35 | 2655 | 4497 | 3 (markup) |
| nasa-geos | 10 | 3 | 2455 | 2575 | 3 (markup) |
| nasa-eclipse | 47 | 0 | 394 | 394 | 0 |
| samsung-korean | 83 | 0 | 5658 | 5658 | 0 |
| boe-stability | 100 | 0 | 2690 | 2690 | 0 |
| kdi-outlook | 181 | 10 | 15 | 15 | 0 |
| ipcc-synthesis | 186 | 159 | 78 | 975 | 27 (markup) |
| nist-handbook | 74 | 0 | 1553 | 1573 | 0 |
| 8 other files | 33 | 0 | 0 | 0 | 0 |

The script counts OCR text as "repeated" because OCR text has no PDFium glyphs; the split by block
source is mine (`conservation_detail.py`). Every page with lost characters carries a removal or repair
warning: `native_occluded_text_removed`, `duplicate_text_removed`, `native_mapping_refined` (for example
`Fme`→`time` on tempo pages), or on dino-iccv2021 p3 the math repairs that turn `6=` into `≠`. I traced
ipcc-synthesis p38 (93 lost letters): the stock text holds a second copy of labels such as "a) Net
global greenhouse gas (GHG) emissions" 5 pt away that the render does not show, so the removal is
correct. I did not trace every page.

On the 21 reference pages, sailing_pdf's character differences against stock PDFium are explained the
same way (dino p3: +162 markup; tempo p7: +212 OCR; ipcc p33: −19 duplicate axis digits; tempo p17/22/23:
mapping fixes; tempo p21: −7, the date `6/17/14` hidden under a text box). Against the PPTX text
sailing_pdf misses no character on any slide.

## 8. What looks safe to fix next

The next steps below are the original recommendations. Implementation and
installation outcomes are in the [November 12 re-audit](reading-order-reaudit-2026-11-12.md).

| change | expected effect | risk |
|---|---|---|
| Defect 1: order fragments of one row by x in `_get_lines` and `paragraph_blocks` (Python + C) | fixes header/contents/table-row inversions on up to 338 corpus pages | broad; diff all pages before/after |
| Defect 6: script attachment by overlap with the base row; accept `1,2`, `∗†‡` | author markers and formulas stay with their word | moderate; math repair interacts |
| Defects 2, 4: non-prose and sparse-sidebar column detection on native pages | chart grids and spreads read panel by panel | design work; needs new references |
| Defect 3: gutter detection before fragment merging | posters, large-type slides | design work |
| Defects 5, 7: THR on lines/cells instead of ColumnFix paragraphs; y-cut preference for tick columns | forms, OCR'd figures | design work |
| Defect 8: reject OCR words in banner graphics / script mismatch | removes noise before titles | medium; OCR recall |

## 9. Limits of this audit

- One annotator drew every reference. The partial orders encode the ambiguity I saw; a second
  reader may disagree with some boxes or ranks (all are in the JSON).
- 21 pages from 9 documents; 11 are slides with few constraints, and the poster supplies over half of
  the region pairs. Per-page scores matter more than the totals.
- Tables, charts and equations are mostly scored at region level only. Within-table order is scored
  only where rows are single lines (dino p5, the BoE contents rows).
- OCR words exist only in sailing_pdf output, so OCR-only regions score sailing_pdf alone.
- The PDFium baseline is stock pypdfium2, not sailing's bundled engine.
- The same-row scan is a heuristic proxy, not a hand-checked count.
- Causes in section 6 are hypotheses supported by traces; none was confirmed by changing code.

## 10. Reproduction

The harness is in `.venv/reading-audit/` (scratch, not versioned): `audit_lib.py` (engines, scores),
`specs.py` (references), `evaluate.py`, `aggregate.py`, `same_row_scan.py`, `conservation_detail.py`,
`minimize_rowsort.py`, `row_gaps.py`, `tempo_banner_ocr.py`. Examples:

```
python benchmarks/reading_order.py
python benchmarks/conservation.py .venv/web-real-corpus/ipcc-synthesis.pdf
python .venv/reading-audit/evaluate.py dino-p5 kdi-p19 cern-poster
python .venv/reading-audit/minimize_rowsort.py boe-stability.pdf 5 435 456
python .venv/reading-audit/row_gaps.py cern-poster.pdf 1 1011 3090
```
