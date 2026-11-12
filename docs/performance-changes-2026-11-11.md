# Result-identical performance changes, 2026-11-11

This change implements rows 1, 2 and 3 of section 5 of
[performance-audit-2026-11-11.md](performance-audit-2026-11-11.md), in Python only. Three files changed:
`sailing_pdf/_reading_order.py`, `sailing_pdf/_native_visibility.py` and `sailing_pdf/_table_backgrounds.py`.
One test module was added: `tests/test_perf_equivalence.py`.

- Old and new code were compared in the same process, over 19 corpus PDFs (815 pages, OCR off) and 6 tempo-paired
  pages with OCR auto. Page results, words and layouts had 0 mismatches. 6,177 direct calls of the changed functions
  had 0 mismatches. 91,438 paths skipped by the new bounds check were each re-read, and in every case the old reader
  rejected the path too.
- Speed, fresh processes, median of 3 runs: kdi-outlook `extract()` took 42% less time. ipcc-synthesis took 17% less
  for `extract()` and 34% less for `analyze_pdf`. dinov2-v2 took 17-18% less for both calls.
- Test failures found during the session also fail with the old code swapped in. They come from the concurrent
  line-ordering change, not from these three changes (see Tests).

## Changes and why results stay identical

### 1. `_reading_order._clean_nearby` (audit candidate 1a)

- **Change:** the neighbour list is built in one list display that unpacks the 9 cells: `[*get((x-1, y-1), ()), ...]`.
  It replaces three per-glyph comprehensions/generators (the 9 buckets, `sum(len(...))`, then a flatten). The cell
  that `here = cells.get((x, y))` fetched is reused for the insert, instead of calling `setdefault`.
- **Why identical:**
  - The cells are listed in the old order, dx outer and dy inner, so `near` has the same items in the same order.
  - `len(near)` equals the old bucket sum, so the budget and its early `return glyphs, 0, True` happen at the same
    glyph.
  - The tolerance expression, the order of `clusters(glyph, other)` calls and the 16-glyph cell cap are unchanged.
  - `near` is a copy made before the insert, so appending to `here` cannot change the glyphs being compared.
  - `MAX_GLYPH_COMPARISONS` is still read at call time, so tests that monkeypatch it still work.
  - Integer cell keys were left out. They need a coordinate range guard or a pre-pass, and either one changes
    behaviour for non-finite coordinates.

### 2. Visibility probe (`_native_visibility`, audit candidate 2)

- **`_covers`:**
  - `_rectangle` is called only for 4- or 5-segment paths. Its first test returns None for any other count.
  - Before `_rectangle`, a path that the new class `_Narrow` proves to be smaller than 2 x 2 pt is skipped.
    `_rectangle` would return None for it at `box.width < 2 or box.height < 2`.
  - `_Narrow` makes one `FPDFPageObj_GetBounds` call. Only when the bounds are small does it also make
    `FPDFPath_GetDrawMode` and `FPDFPageObj_GetMatrix` calls to confirm the skip.
- **Candidate loop in `_covered_glyphs`:**
  - A glyph whose object rank is at or after the last cover's paint order (`rank >= max(order)`) is skipped before
    `FPDFText_GetCharBox`. A cover qualifies only if `order > rank`, so such a glyph can never be a candidate, and
    the char-box query has no side effects.
  - Object addresses come from a copy of `FPDFText_GetTextObject` with a `c_void_p` result. This replaces one
    pointer object and one `ctypes.cast` per glyph. The text-object keys are the same integers (or None for NULL).
    If the function was monkeypatched with a Python callable, the copy falls back to `_key`.
  - The four `c_double` buffers and their `byref`s are allocated once. `GetCharBox` writes all four on success, and
    the values are read only after a success.
  - The `Box` is built only for real candidates. `box.width <= 0` is `x1 - x0 <= 0` for the finite values that
    reach the test.
  - For candidates, the `FPDF_PAGEOBJECT` handle is fetched again with the original function, because
    `_differential` needs a typed pointer. The address is the same.
- **Proof for `_Narrow`:**
  - **Containment:** for an unstroked path, PDFium's bounds come from `CPDF_PathObject::CalcBoundingBox`. That is
    the box of all path points (`CFX_Path::GetBoundingBox`), mapped corner by corner through the path matrix
    (`TransformRect`). Every mapped point therefore lies inside the bounds. The sailing PDFium patch does not touch
    this code.
  - **Float32 error:** PDFium computes the bounds in float32. The proof needs at most one non-zero entry per matrix
    row (`a` or `c`, and `b` or `d`), which covers scales, flips and quarter turns. Each bound is then
    `fl(fl(p) + e)` for a single product `p`, off by at most about `2**-24 * (2|bound| + |translation|)`.
  - **Margin:** the skip needs the extent to be below `limit - margin`, where
    `margin = 0.01 + 1e-6 * (|visible e| + |visible f| + (|a|+|b|+|c|+|d| of visible) * (|bounds| + |e| + |f|))`.
    That is more than 8 times the float32 error of each extent, carried through the visible matrix. It also covers
    the double rounding of the segment readers. The largest excess actually observed, point extent minus bounds
    extent, was 0.00049 pt on boe-stability. A fixed 0.01 pt margin would fail for translations above about 80,000
    pt. The relative term covers that case.
  - **Edge cases.** In each of these, `_Narrow` returns False and the old segment read runs:
    - stroked paths, whose bounds follow the line width, which can be negative;
    - rotated or sheared matrices;
    - a `GetBounds`, `GetDrawMode` or `GetMatrix` call that fails. The raw calls return false; they do not raise
      `PdfiumError`;
    - NaN or infinite bounds, translations or margins, because every comparison is then false.
  - **Not affected:** Form XObject children are never queried, since `_covers` returns None at the first Form
    object. Clipping changes neither the bounds nor the segment readers. Zero-size bounds can only come from a path
    whose points all coincide, which the readers reject too.
- **Unchanged:** all budgets, limits, warnings and exception handling. The 2-second `_Renders` deadline still starts
  in `filter_glyphs`. Faster scans only reach the crops earlier.

### 3. `_table_backgrounds.filter_edges` (audit candidate 3)

- **Change:** a 5-segment, filled, unstroked path is skipped before `_matrix` and `_segments` when
  `_Narrow(visible)(obj, width * .3, height * .3, unstroked=True)` proves it narrower or lower than the size test
  allows. The draw mode was already read just before this point.
- **Why identical:**
  - A vertical edge's position is the midpoint of two point x coordinates, so it lies within the points' x range.
    Horizontal edges are the same in y. So `right - left` and `bottom - top` cannot exceed the points' extents, and
    the original test `right - left < width * .3 or bottom - top < height * .3` would reject the path.
  - Nothing runs between the new check and the size test except pure reads, so `candidates` and the removal
    counters are unchanged.
  - `visible` may include the `_native_geometry` frame (a scaled quarter turn). The extents and the margin use the
    general visible matrix.

## Exactness evidence

The HEAD versions of the three modules were loaded from `git show HEAD:...` as `sailing_pdf._head_*`, inside the
live package. Old and new were swapped through the entry points (`clean_glyphs`, `filter_glyphs`, `filter_edges`) in
the same process, so the concurrent `paper_columnfix`/`_native` changes affected both sides equally. Harness:
`.venv/perf-impl/ab_check.py`, `ab_corpus.py`. The corpus run was repeated after the last code edit. That edit was an
`abs()` on the bounds extents, which can only skip fewer paths. The repeat gave identical counts. Raw results are in
`.venv/perf-impl/ab-final2/summary.json`.

| Check | Count | Mismatches |
|---|---:|---:|
| Corpus PDFs, SHA-256 equal to the pinned manifests | 19 | 0 |
| Pages, `Settings(ocr="off")`: `extract()` `to_dict()` / `get_text("words")` / `analyze_pdf` result / every line's `words` | 815 each | 0 |
| Same, new code without the checking wrappers | 815 each | 0 |
| tempo-paired, OCR auto, pages 2, 3, 7, 8, 13, 14 (OCR applied on 2, 3, 7, 13): page dict and words | 6 each | 0 |
| Direct calls, old and new on the same inputs: `_clean_nearby` (fresh `SharedGlyphs` twin; identity of kept glyphs, counts, flag) | 819 | 0 |
| `_covers` (text ranks and merged covers) | 1,852 | 0 |
| `_covered_glyphs` (result and memo; 48 calls removed glyphs) | 1,904 | 0 |
| `filter_edges` (edge lists and identity; 6 calls changed edges) | 1,602 | 0 |
| `_Narrow` skips re-read: old `_rectangle` is None, or the old `filter_edges` size test rejects, and point extent < limit | 91,438 (36,420 covers, 55,018 edges) of 110,899 queries | 0 |
| Pure-Python core (`SAILING_PDF_PURE_PYTHON=1`), dinov2-v2, tempo-paired, irs-1040: all checks above | 58 pages | 0 |

`tests/test_perf_equivalence.py` (38 cases, 0.7 s) keeps verbatim copies of the replaced code as references:

- `_clean_nearby` on 3 slow-path published pages, and on hostile quarter-point stacks. The stacks include round()
  ties, negative cells, full cells and small budgets, and check the order of cluster calls.
- `_Narrow` skips on 4 published pages: each skipped path is checked against the old readers.
- The `_Narrow` guards, using fake raw functions: failed query, stroke, rotation, NaN, infinity, a far translation,
  and an extent within 0.01 pt of the limit.
- The candidate loop on tempo-paired p19, nasa-geos p8 and kdi-outlook p8. The crop boxes the new code renders must
  equal the old loop's candidates.

## Speed

Each run is a fresh process with imports excluded and `Settings(ocr="off")`. `extract()` has tables on.
`analyze_pdf` does text only. There were 3 rounds, with the old/new order alternating and the jobs shuffled (60 runs).
Cells show the median in seconds, with the min-max range in parentheses. "paired" is new/old within a round, given as
median [min, max]. Other agents were active: system CPU load during runs had a median of 18-30% per document, and
ranged from 12% to 65%.

| Document (pages) | API | old s | new s | change | paired |
|---|---|---:|---:|---:|---:|
| kdi-outlook (181) | extract | 4.068 (3.895-4.116) | 2.351 (2.316-2.361) | **-42.2%** | 0.578 [0.563, 0.606] |
| kdi-outlook | analyze_pdf | 0.621 (0.593-0.629) | 0.602 (0.579-0.631) | -3.0% | 0.977 [0.970, 1.003] |
| ipcc-synthesis (186) | extract | 3.881 (3.878-3.935) | 3.233 (3.135-3.776) | **-16.7%** | 0.834 [0.808, 0.960] |
| ipcc-synthesis | analyze_pdf | 4.239 (3.750-4.290) | 2.785 (2.726-2.801) | **-34.3%** | 0.653 [0.643, 0.743] |
| dinov2-v2 (32) | extract | 0.495 (0.489-0.532) | 0.414 (0.406-0.440) | **-16.5%** | 0.835 [0.764, 0.900] |
| dinov2-v2 | analyze_pdf | 0.422 (0.395-0.437) | 0.348 (0.316-0.389) | **-17.5%** | 0.825 [0.723, 0.985] |
| irs-1040-2025 (2) | extract | 0.162 (0.145-0.177) | 0.150 (0.133-0.160) | -7.1% | 0.917 [0.903, 0.929] |
| irs-1040-2025 | analyze_pdf | 0.097 (0.095-0.103) | 0.097 (0.096-0.100) | +0.4% (noise) | 1.022 [0.930, 1.032] |
| tempo-paired (24) | extract | 0.196 (0.196-0.272) | 0.175 (0.167-0.178) | -11.1% | 0.852 [0.656, 0.890] |
| tempo-paired | analyze_pdf | 0.165 (0.155-0.185) | 0.158 (0.135-0.166) | -4.5% | 0.900 [0.870, 0.955] |

The ipcc `analyze_pdf` saving (1.45 s) is larger than the measured stage saving (0.92 s). One old run was 3.75 s,
against a median of 4.24 s, and against the old minimum the change is -26%. Read -26% to -34% as the range. In two
additional fresh runs of each variant (`gc_probe.py`), ipcc `analyze_pdf` dropped from 4.05/3.65 s to 2.90/2.71 s.
Time in the cyclic GC fell only slightly: 63-77 ms to 51-59 ms on ipcc, and 82-95 ms to 24-32 ms on kdi `extract`
(143 to 61 gen-0 collections).

Per stage, median ms per whole run (`perf_counter` wrappers on the active implementation; the candidate loop is
`_covered_glyphs` minus `_covers`, and includes its text page build):

| Stage | kdi extract | ipcc extract | ipcc analyze | dinov2 extract | dinov2 analyze | irs extract | tempo extract |
|---|---:|---:|---:|---:|---:|---:|---:|
| `_clean_nearby` | 2.0 → 1.2 | 1104 → 590 | 1576 → 672 | 152 → 82 | 176 → 98 | - | 3.1 → 2.1 |
| `_covers` | 932 → 435 | 7.6 → 8.4 | 5.3 → 4.1 | 6.4 → 6.0 | 0.9 → 1.0 | 14.1 → 16.1 | 10.4 → 10.5 |
| candidate loop + text page | 811 → 226 | 91 → 47 | 41 → 22 | 0.2 → 0.2 | - | - | 51 → 24 |
| `filter_edges` | 571 → 202 | 77 → 48 | - | 3.5 → 3.8 | - | 11.2 → 7.2 | 9.2 → 6.7 |

The in-process stage ratios, measured on the same loaded pages with 3 alternating repetitions, were:

- `_clean_nearby`: 1.85x on ipcc and dinov2.
- `_covers`: 1.80x on kdi, and 0.94-0.99x on irs-1040 and tempo-paired.
- `filter_edges`: 2.45x on kdi and 1.47x on irs-1040.

`_covers` is about 2 ms (5-14%) slower on irs-1040. Its 321 four- and five-segment paths after the first text are all
at least 2 x 2 pt (84 of them are also stroked), so the bounds query is extra work that saves nothing there. The page
is still 7% faster overall because of `filter_edges`. On tempo-paired, the thin unstroked paths sit on the 4 pages
where `_covers` stops early: 3 have an image over 8 MP and 1 has more than 2,000 objects. The other 20 pages have only
2 provable skips, so that stage is unchanged.

## Tests

| Module | Result |
|---|---|
| tests/test_perf_equivalence.py (new) | 38 passed |
| tests/test_reading_order.py | 20 passed |
| tests/test_native_text_clusters.py | 6 passed |
| tests/test_tables.py | 18 passed |
| tests/test_extraction.py | 22 passed |
| tests/test_adversarial.py (monkeypatches `MAX_GLYPH_COMPARISONS`) | 26 passed |
| tests/test_real_math_rule_reuse.py (wraps `filter_edges`) | 2 passed |
| tests/test_real_math_structure.py (patches `needs_geometry`) | 9 passed |
| tests/test_native_ruby.py | 10 passed, 1 failed: `test_published_ruby_word_api_and_native_layout_share_the_reordered_line` |
| tests/test_web_real.py (all 310 cases, 123 s) | 303 passed, 7 failed: `chart_grids_and_other_tables_keep_prior_word_sequence_without_cell_evidence` [ipcc-38, ipcc-91, ipcc-92, samsung-9], `plot_grids_keep_whole_words_and_all_characters[38-...]`, `lettered_panel_order_matches_native_analysis_and_public_words` [off, auto] |
| `ruff check --select E9,F` on the 3 modules and the new test | passed |

The 8 failures are pinned word-sequence hashes (4), character counts compared between two pipelines on ipcc page 38
(3), and text versus words on the ruby page (1). All of them fail in the same way with the HEAD versions of the three
stages swapped in (`pytest -p swap_old_plugin`, `.venv/perf-impl/swap_old_plugin.py`), so these changes do not cause
them. They match the concurrent `_get_lines`/`paragraph_blocks` row-ordering change in `paper_columnfix.py`, which
`git diff` shows, while `_native.pyd` has not yet been rebuilt. The corpus A/B above found no output difference
between old and new.

## Not verified / limitations

- **Upstream code:** the containment argument relies on PDFium's `CalcBoundingBox`/`TransformRect`, read from
  upstream sources. It was checked empirically on 91,438 skips, but there is no proof inside the binary itself.
- **pypdfium2 engine:** the pypdfium2 engine (`SAILING_PDF_ENGINE`) was not run. The changes use only the same raw
  functions.
- **Timing-dependent behaviour:** `_Renders` has a 2-second deadline. The new code can change a result only on a
  page where the old code would have run out of that time budget, which no corpus page did.
- **Not done:** the C ports (audit 1b, 2b, #7) and a faster `_rectangle` for wide paths.
- **Scope of the speed runs:** `workers=1`, OCR off, on a shared machine. Use the ratios rather than the absolute
  seconds.

## Reproduce

All scripts are in `.venv/perf-impl/`:

- `ab_corpus.py OUTDIR 5` runs the full exactness A/B.
- `speed_ab.py OUT.jsonl 3 PDF...` followed by `summarize_speed.py OUT.jsonl` runs the speed measurements.
- `stage_bench.py clean|covers|covered|edges PDF...` gives the in-process stage ratios.
- `swap_old_plugin.py` is a pytest plugin that runs tests with the old code.
