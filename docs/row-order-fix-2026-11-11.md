# Row-order fix: fragments of one visual row read left to right (2026-11-11)

Fixes defect 1 of [reading-order-audit-2026-11-11.md](reading-order-audit-2026-11-11.md) (section 6.1).
Changed: `sailing_pdf/paper_columnfix.py` (`_get_lines`, `paragraph_blocks`, three private helpers),
`sailing_pdf/_native.c` (`lines()`, `paragraph_blocks()`, three static helpers), new
`tests/test_row_order.py`, and seven expectations in five existing tests (section 7).
Scratch harness and raw data: `.venv/rowfix/` (not versioned; `scripts/` holds every script named below).

## 1. Root cause (confirmed)

`_get_lines` splits each `_text_rows` row into fragments at wide gaps, gives each fragment its own
box centre, and sorts all fragments by `(y, x0)`; `paragraph_blocks` sorts its lines by `(y, x0)` again.
The native `lines()` and `paragraph_blocks()` do the same. Centres of one row's fragments differ by
font metrics or float noise, and that difference outranks x. Traced with `scripts/confirm_mechanism.py`
on the unchanged package; the native core and `SAILING_PDF_PURE_PYTHON=1` print identical traces:

| page | fragments in returned order (centre y) | paragraph |
|---|---|---|
| boe-stability p5 header | `Page 4` 45.961, `Bank of England` 46.107 | `Page 4 Bank of England` |
| boe-stability p5 contents | `44` 445.919922, `In focus – …` 445.919952, `4:` 445.919998 | `44 In focus – Contributing to sustainable growth 4:` |
| dino-iccv2021 p5 Table 2 | `RN50` 205.694, `23 1237 69.1 60.7` 205.712, `SCLR [11]` 205.739 | `RN50 23 1237 69.1 60.7 SCLR [11]` |
| kdi-outlook p19 chart titles | right title 198.994, left title 199.033 | right title first |

## 2. Rule

Two lines share a visual row when, with `a` the row's first line in `(y, x0)` order,
`b.y - a.y <= min(0.5, 0.15 * min(a.bbox.height, b.bbox.height))`.
A row run starts at a line and takes the following lines (in `(y, x0)` order) that pass this test
against that first line, so a run never spans more than the limit.

- `_get_lines`: after building the fragments of one `_text_rows` row, the fragment keys `(y, x0)` are
  sorted (stable), cut into runs by the rule, and every fragment of a run gets the key of the run's
  first line (`_row_keys`). The existing stable sort by key then emits each visual row's fragments
  together, left to right. Fragments of different `_text_rows` rows are never grouped.
- `paragraph_blocks`: after the `(y, x0)` sort, runs are cut by the same rule and each run is re-sorted
  stably by `x0` (`_left_to_right`). Paragraph grouping then runs unchanged on that order.
- Python: `_ROW_SHARE, _ROW_CAP = 0.15, 0.5`, `_row_ends`, `_row_keys`, `_left_to_right`
  (`paper_columnfix.py:701-755`, call sites 828 and 913). C: `ROW_SHARE`, `ROW_CAP`, `box_height`,
  `row_limit`, `row_keys` (`_native.c:1184-1225`, call 1390), `left_to_right` (1750-1780, call 1824).
- Total order: every sort is stable or carries the position as tie, so the result depends on input
  order only through Python's stable-sort semantics. Cost: one linear scan plus small sorts of
  multi-fragment rows. C mirrors Python operation by operation (Python `min`/`max` tie semantics,
  `Box.height = max(0.0, y1 - y0)`).

## 3. Threshold evidence

Recorded from the real pipeline (every `_get_lines` and `paragraph_blocks` call during `extract()`,
OCR off, 815 pages, plus tempo-paired p2/7/13 with OCR auto; `scripts/measure_offsets.py`,
`analyze_offsets.py`, `offsets-before-analysis.txt`). Offsets are centre differences.

| population | n | p1 | p5 | p50 | p95 |
|---|---|---|---|---|---|
| fragments of one `_text_rows` row, same `paragraph_blocks` call (offset from the row's top line) | 4,929 | 0.000 | 0.000 | 0.153 pt | 3.17 pt |
| same, relative to the smaller line height | 4,929 | 0.000 | 0.000 | 0.016 | 0.346 |
| consecutive lines of different rows, same call | 23,776 | 4.16 pt | 6.56 pt | 14.4 pt | 42.7 pt |
| ... of the same paragraph | 17,494 | 3.80 pt | 6.03 pt | 12.1 pt | 18.0 pt |
| ... relative to the smaller height (all / same paragraph / CJK lines / script-like) | | 0.428 / 0.405 / 0.430 / 0.275 | 0.677 / 0.618 / 0.619 / 0.484 | | |

Fragments of one row: 1,541 pairs at ≤ 0.001 pt, 96 in (0.001, 0.01], 600 in (0.01, 0.1], 757 in
(0.1, 0.25], 287 in (0.25, 0.5], 570 in (0.5, 1], 1,078 above 1 pt. The tail above 1 pt is mostly
different visual lines that `_text_rows` puts in one row (sidebars and undetected columns, e.g. 7.9 pt
apart on samsung p33), not one row of text.
Different rows: only 13 consecutive pairs in the corpus are ≤ 2 pt apart: two OCR noise pairs, a
bullet beside its item (dino p2, 0.448 pt), three pairs at 0.89-1.0 pt (a quote glyph, a `+` sign and a
label beside a line, all on the same visual row), the closest superscripts (ipcc p73 `94`: 1.475 pt and
0.24 of its height; p71 and p118: 1.527 pt, 0.249) and pairs at 1.58 pt or more.

Rules tried (`scripts/analyze_offsets.py` on the recorded `paragraph_blocks` inputs; audit and corpus
runs with a pure-Python candidate copy, `scripts/run_candidates.ps1`, `dump_candidates.ps1`):

| rule | clusters mixing different text rows | text-row groups kept whole | audit pages lowered | tie-type jumps left (of 670) |
|---|---|---|---|---|
| cap 1.0 pt, 0.15 h (first build) | 4, plus 2 with OCR lines | 71.4% | tempo-s21 | 18 |
| **cap 0.5 pt, 0.15 h (final)** | **1 (the bullet), plus 1 with OCR lines** | **57.9%** | **none** | **27** |
| cap 1.0 or 0.5 pt plus box containment, ε 0.01-0.1 (C3-C7) | not measured | not measured | none (C3-C6) | 187-243 (C3, C4, C6, C7) |

With the 1 pt cap, tempo-paired p21 map labels staggered by 0.757 pt (`(hourly)` of one label beside
`TEMPO` of the next, both 21.9 pt tall) were read by x and split both labels (line LCS 1.000 → 0.941).
The 0.5 pt cap keeps them and still covers the tie mass. Margins: consecutive paragraph lines 3.80 pt
at p1 (7.6× the cap) and 0.405 of the height (2.7× the 0.15 share); the closest superscript 1.475 pt
(2.95×) and 0.24 of its height (1.6×); tight leading (ipcc p38: pitch 6.85 pt, boxes 8.9 pt) and CJK
prose (samsung p5: pitch 15.0 pt, boxes 11.9 pt) are far outside. Same-row fragments 0.5-1.5 pt apart
(symbol fonts in dinov2 p12 tables, samsung page footers) keep their old centre order.

## 4. Corpus before/after (all 20 files, OCR off; tempo-paired p2/7/13 also OCR auto)

`before` = copy of the package taken at the start (13:30, in-place `_native.pyd`, which is the same build
as its `_native.c`: 4 bytes differ, PE timestamps); `after` = the same copy with only `paper_columnfix.py`
and the new `_native.pyd`. Two `before` runs were identical. Recorded per page: `extract()` blocks (type,
content, rect, source, zone, reading order), `analyze_pdf` lines and paragraphs, `get_text("words")`
(`scripts/dump_corpus.py`); classified by `scripts/classify_diff2.py`. (a): the same items, and every
pair whose order changed sits on one visual row and now reads left to right. (b1): (a) plus paragraph or
block boundaries that moved, each next to a moved fragment (checked for every boundary change). (b2):
anything else.

| document | pages | unchanged | (a) | (b1) | (b2) | words changed |
|---|---|---|---|---|---|---|
| boe-stability | 100 | 1 | 99 | 0 | 0 | 99 |
| cern-poster | 1 | 1 | 0 | 0 | 0 | 0 |
| dino-iccv2021 | 11 | 1 | 9 | 1 | 0 | 6 |
| dinov2-v2 | 32 | 18 | 14 | 0 | 0 | 6 |
| eci-altona-documentation | 32 | 29 | 3 | 0 | 0 | 3 |
| eci-altona-visual | 1 | 0 | 1 | 0 | 0 | 1 |
| ipcc-synthesis | 186 | 109 | 64 | 13 | 0 | 44 |
| ircc-imm5257e | 1 | 1 | 0 | 0 | 0 | 0 |
| irs-1040-2025 | 2 | 0 | 2 | 0 | 0 | 1 |
| jp-constitution-vertical | 16 | 16 | 0 | 0 | 0 | 0 |
| jp-romanization | 7 | 6 | 0 | 1 | 0 | 1 |
| jp-senate-bill | 3 | 3 | 0 | 0 | 0 | 0 |
| kdi-outlook | 181 | 85 | 89 | 7 | 0 | 41 |
| nasa-eclipse | 47 | 36 | 11 | 0 | 0 | 10 |
| nasa-geos | 10 | 8 | 2 | 0 | 0 | 0 |
| nist-handbook | 74 | 58 | 10 | 6 | 0 | 15 |
| samsung-korean | 83 | 24 | 50 | 8 | 1 | 38 |
| tempo-paired | 24 | 21 | 3 | 0 | 0 | 0 |
| tempo-paired, OCR auto p2/7/13 | 3 | 3 | 0 | 0 | 0 | 0 |
| uscis-i9 | 4 | 1 | 1 | 2 | 0 | 2 |
| **total** | **818** | **421** | **358** | **38** | **1** | **267** |

No page changed text, kind, column split, warnings, tables or images. On 55 changed pages only the
`analyze_pdf` line list changed (for example two-column pages, where a row's left and right column
lines now come left first). The audit's same-row detector (`scripts/scan_jumps.py`, 772 upright pages,
OCR off): 1,262 backward jumps on 324 pages before, 606 on 176 after; jumps with centre offsets below
0.5 pt (the tie signature): 670 on 263 pages before, 27 on 22 after.

(a) examples: all 99 boe running headers `Page N Bank of England` → `Bank of England Page N`; contents
rows; dino p5 `Supervised RN50 23 1237 79.3 79.3 SCLR [11] RN50 23 1237 69.1 60.7 …` and the header
`Method Arch. Param. im/s Linear k-NN`; kdi p19 `국내 주요 시장금리 실질구매력과 실질임금 증가율 추이`;
chart axis rows such as `2100 2000 2015 2050` → `2000 2015 2050 2100` (ipcc p33).

(b1), 38 pages, by template (renders checked: ipcc p98 heading row, kdi p142 chart titles; dino p8 from
the extracted rows):

| template | pages | what moved |
|---|---|---|
| two-column ipcc pages read as one column, section heading level with a right-column line | ipcc 58, 68, 84, 98, 101, 102, 104, 120, 127, 129 | the heading now precedes that line, which joins the heading's paragraph instead of standing alone before it; both outputs interleave the columns (audit defect 2) |
| infographics | ipcc 41, 96, 113 | labels of one row now left to right; label paragraphs regroup |
| side-by-side chart titles, units and ticks | kdi 18, 55, 57, 142, 146, 147, 156 | e.g. p142 `주요국의 주가 변화` (x 154) now before `미국 주가변동성과 신흥국 가산금리` (x 307); titles and unit labels join or split by the short-line rule |
| tables | dino 8, jp-romanization 2 | dino Table 7 rows now whole: `1 DINO X ✗ X CE ✗ 72.8 76.1`, `9 SwAV ✗ X X CE ✗ 64.7 71.8` (before, row cells were attached to the neighbouring rows) |
| scanned catalogue cards and forms (OCR text layer) | nist 5, 38, 50, 51, 60, 72 | call-number and author fragments regroup |
| two-column pages with boxes and charts | samsung 16, 17, 21, 28, 40, 48, 64, 67 | headings and box labels level with body lines regroup |
| form | uscis-i9 1, 3 | the signature-label row becomes its own paragraph |

Paragraph grouping still compares consecutive lines; after the reorder, a row's last line is its
rightmost fragment, so gap, type-size and heading tests can fall differently next to a reordered row.
Corpus-wide 55 paragraph merges and 12 splits (58 block-boundary changes) against about 11,500 paragraphs.
(b2), samsung p74 (GRI index read as one column): rows read left to right (`2-19 보수 정책 ● -`), but
the extract-level gap test now compares the next row with `-` (bottom 345.42) instead of `●` (343.47),
so two paragraphs merge and the small table block detected in the right column (y 97-131) now follows
text down to y 402 instead of y 345. The page is read row by row across both table columns before and after.

## 5. Audit scores (`.venv/reading-audit/evaluate.py` scoring, default settings, 21 reference pages)

Region pairs / word-pair agreement / line LCS / word LCS; unchanged values once.

| page | before | after |
|---|---|---|
| dino-p5 | 28/28 / 1.000 / 1.000 / 0.967 | word LCS **0.998** |
| kdi-p19 | 73/76 / 0.957 / 0.909 / 0.960 | **74/76 / 0.958 / 1.000 / 1.000** |
| boe-p5 | 1/1 / 1.000 / 1.000 / 0.968 | word LCS **1.000** |
| ipcc-p33 | 131/132 / 0.9628 / 0.719 / 0.854 | word pairs **0.9630** |
| dino-p1, dino-p3, tempo s2 s5 s7 s8 s9 s13 s14 s17 s21 s22 s23, samsung-p12, irs-p1, jp-vertical-p2, cern-poster | as in the audit | identical |

No page went down (the 1 pt build lowered tempo-s21, section 3).

## 6. Tests

New `tests/test_row_order.py` (25 tests): traced rows on hash-pinned pages (all 99 boe headers, contents
rows, dino Table 2 rows and header, kdi titles, `analyze_pdf` lines), the pure-Python reference in a
subprocess on the same pages, negative controls (tight leading ipcc p38, CJK prose samsung p5, the
ipcc p73 superscript, the two-column dino p3 column order, the staggered tempo p21 labels) and rule
tests in both cores (row limit at 0.5 / 0.51 pt and 0.15 h, scripts, tight lines, input-order
independence). It passes on the after copy and fails 13 tests on the before copy (the controls pass on both).

71 modules (1,144 tests) were run on both copies, pytest pointed at the real `tests/` and the package
imported from the copy (`-p no:cacheprovider`, a plugin aborting the run unless `sailing_pdf.__file__`
is in the copy). After: 1,119 passed, 23 failed, 2 skipped; every failure fails identically on the
before copy. Before (with the updated tests): 1,099 passed, 43 failed.

| module | after pass/fail | note |
|---|---|---|
| test_row_order | 25/0 | new |
| test_native, test_native_differential | 3/0, 11/0 | test_native_differential also 11/0 at `SAILING_PDF_FUZZ_ITERATIONS=20` (seed `rowfix-final-0.5`) |
| test_reading_order, test_human_order, test_tables, test_extraction, test_cjk_vertical, test_native_text_clusters | 20/0, 13/0, 18/0, 22/0, 10/0, 6/0 | |
| test_real_native_paragraphs, test_real_nested_lists, test_real_native_code, test_real_math_structure, test_real_inline_scripts | 9/0, 5/0, 5/0, 9/0, 11/0 | test_real_native_code: expectation updated |
| test_real_math_encoding, test_real_math_primes, test_real_math_overlays | 13/0, 6/0, 7/0 | expectations updated |
| test_web_real | 303/7 | 3 expectations updated; 7 pre-existing failures |
| test_perf_equivalence | 24/14 | pre-existing: needs `_native_visibility._Narrow`, which the 13:30 copy does not have (concurrent edit) |
| test_native_ruby | 10/1 | pre-existing (jp-romanization table separators) |
| test_ocr_refine | 40/1 | pre-existing (timeout 2.946 vs 3, timing) |
| 50 further modules (OCR, geometry, CLI, isolation, images, caches, deadlines, robustness, adversarial, colour/light text, ligatures, Korean connectors, hyphens, rule tables, ...) | all pass | test_ocr skips 2 (Korean OCR test data) |

Pre-existing test_web_real failures: chart-grid hash pins ipcc-38, -91, -92 and samsung-9; plot grids
[38]; lettered panels [off] and [auto] (extra `_ { }` characters). Not run: test_engine_parity,
test_install_wheel, test_parallel_resources, test_process_pipe_lifetime. Subprocess tests that start
`python -m sailing_pdf` with the repository as working directory (2 in test_extraction, 1 in
test_web_real, 2 in test_robustness) import the real tree, not the copy; they passed there.

## 7. Expectations changed (frozen snapshots of the old order, each checked on the render)

| test | before | after | render check |
|---|---|---|---|
| test_real_native_code `test_real_algorithm_preserves_grid_and_both_columns_without_changing_words`; test_real_math_encoding `test_actual_public_math_symbols_use_one_embedded_font_read`; test_real_math_primes `test_original_math_primes_change_only_failed_zeros_without_ocr`; test_real_math_overlays `test_original_not_equal_changes_presentation_without_losing_source_glyphs` | dino p3 Eq. (1) subscript row, math repairs disabled by the tests: `s` (x 218.4, centre 677.125) then `θs` (x 177.95, 677.395) | `θs` then `s` | θs is the subscript of g at x 178, s that of τ at x 218: left to right is θs, s |
| test_web_real chart grids `[ipcc-synthesis-33]` (hash e956a976… → 1169ee5c…) | `in AR5 (2014) vs. AR6 (2022) relative to 1850–1900`; `than 1850-1900 0 0`; `2100 2000 2015 2050`; `corals forests meadows shores marshes damagedegradation loss water mortality loss` | `relative to 1850–1900 in AR5 (2014) vs. AR6 (2022)`; `0 than 1850-1900 0`; `2000 2015 2050 2100`; `damagedegradation loss water mortality loss corals forests meadows shores marshes` | left panel title and labels before right panel ones; axis ticks in order |
| `[ipcc-synthesis-96]` (405dd802… → d4ff236d…) | `2000 2020 1900 1950`; `≈100 years Protect barriers` | `1900 1950 2000 2020`; `Protect barriers ≈100 years` | ticks in order; `Protect barriers` at x 195, `≈100 years` at x 745 |
| `[samsung-korean-10]` (4ee7c927… → 0b620a2c…) | `1) Alliance for Water Stewardship TF(유관조직 간)에서 현안 논의 및 의사결정` | `TF(유관조직 간)에서 현안 논의 및 의사결정 1) Alliance for Water Stewardship` | table cell at x 200, footnote at x 840 |

The dino p3 swaps exchange exactly those two words (asserted); the re-pinned pages also assert the
prior character count. No assertion was removed.

## 8. Speed (native core, OCR off)

`_get_lines` + `paragraph_blocks` over every page's real glyphs, best of 15 (`scripts/micro_bench.py`,
three alternating rounds): native boe 100 pages 12.16 → 12.18 ms, kdi 168 pages 14.47 → 14.70 ms,
dino 11 pages 5.16 → 5.26 ms; pure Python 92.3 → 93.6, 111.5 → 115.5, 45.4 → 44.5 ms.
Full calls, medians of 3 per round, three alternating rounds (`scripts/speed_probe.py`):

| document | analyze_pdf before | after | extract before | after |
|---|---|---|---|---|
| boe-stability | 0.620 / 0.399 / 0.404 s | 0.469 / 0.420 / 0.383 s | 0.935 / 0.615 / 0.515 s | 0.859 / 0.490 / 0.601 s |
| kdi-outlook | 1.208 / 1.342 / 0.792 s | 1.285 / 0.622 / 0.943 s | 7.30 / 6.51 / 4.99 s | 6.92 / 3.55 / 6.15 s |
| dino-iccv2021 | 0.651 / 0.706 / 0.569 s | 0.666 / 0.443 / 0.615 s | 0.608 / 0.563 / 0.474 s | 0.454 / 0.352 / 0.510 s |

Round-to-round spread (up to 2×, the machine was shared) hides any difference at this level; the
two functions themselves cost 0.2-1.9% more natively (about 0.2 ms per 100 pages) and up to 3.6% in
pure Python.

## 9. Binary and versions

New `_native.pyd`: `.venv/rowfix/build/after-pyd3/_native.pyd`, SHA-256
`6704a85f4384252e795473e603a203d54b590bc77652b2f0bf45d8ee15f596c1`, 51,712 bytes, built by
`build/native-check/build_pyd.py 3.15` (cl 19.51 `/O2 /GL /fp:precise -DPy_LIMITED_API=0x030A0000`, the
setup.py flags) from `sailing_pdf/_native.c` as it is now (SHA-256 `f5c57baa…aec3`). The in-place
`sailing_pdf/_native.pyd` is untouched; install the new one in place before running the real tree's tests.
The one abi3 binary loads on Python 3.10.11, 3.11.9, 3.12.10, 3.13.16 and 3.15.0; on each, native and
pure-Python results agree and are identical across versions (`scripts/cross_version_check.py`: 300
seeded layouts and the traced pages' real glyphs). The only cross-version difference is dino p3 symbol
text (`X`/`∑`), from the Pillow-dependent math restoration (Pillow is installed on 3.15 only). 3.14 is
not installed on this machine; `extract()` was run on 3.15 only.

## 10. Not verified or left open

- The real tree still loads the old binary; the real-tree suite was not run with the new one.
- `_reading_order.spatial_blocks` (regional pages, another agent's file) still sorts leaf lines by
  `(y, x0)`; regional pages (4 in the corpus) keep the tie-break inside such leaves.
- 27 tie-type jumps remain (22 pages) and were not traced one by one; rows 0.5-1.5 pt apart keep
  centre order.
- (b1) pages were checked by template on renders, not every page by eye.
- Pre-existing failures were only shown to fail identically on the before copy.
