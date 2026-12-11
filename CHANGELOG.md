# Changelog

## Unreleased

- Use `pdfnora` as the distribution, Python import, and command name. Build and
  runtime environment variables now use the `PDFNORA_` prefix.
- Refresh the README and examples for the private PDFnora repository.
- Export the PDFium text editing ABI as `FPDF_NoraTextEditingVersion`.

## 0.6.1 — 2026-12-02

- `Page.insert_text` reuses an embedded font across calls and pages, including
  when the same font file is supplied under different paths. Saving can subset
  newly embedded fonts using PDFium. Imported PDFs and fonts carried over by an
  existing-text edit keep their full embedded font programs.
- If PDFium rejects a line in a multiline insertion, remove earlier lines from
  that call and respect PDFium's ownership of the rejected object.

## 0.6.0 — 2026-11-18

- Add `Page.search_for`, `Page.replace_text`, `Page.delete_text` and
  `Document.replace_text` for bundled engines with text editing support.
  Use `pages=` to target specific pages in a document. Saved page content
  drops the original glyphs and preserves the positions of following text.
- Fix isolated extraction on macOS. The child set `RLIMIT_AS`, which macOS
  rejects, so every `isolated=True` call failed with `isolated_process_failed`.
  On macOS isolation now limits time and CPU but not memory. Killing a process
  group whose members already exited no longer raises `PermissionError` there.
- Re-read a short ASCII code that stands alone on its OCR line (a table cell
  or label) when Tesseract reads it below 60 confidence: the crop is read again
  at twice the size, and only a single letter/digit swap with at least 85
  confidence and a 30-point gain replaces it (`ocr_word_refined`). A scanned
  table rotated by 90° read its "A1" cell as "At" at confidence 40.
- Tests draw OCR fixtures with the Type 1 Arial that reportlab ships (the
  `test` extra now needs reportlab 5.1), so every platform recognizes identical
  images; system fonts made Linux and macOS read them differently. The two
  reference files whose hashes tests pin are checked out with CRLF everywhere.
- Add `extract_text(source)` and `Page.get_text("raw")`: each page's text in
  the PDF's content order, without reading-order, table or OCR work, on the
  terms of PyMuPDF `get_text()`. On 12 published documents it took 1.15 s
  against 1.89 s for PyMuPDF, faster on every document
  ([measurement](docs/performance-audit-2026-11-17.md)).
- Speed up `analyze_pdf` and `extract` without changing results. The
  duplicate-glyph pass visits only glyphs with a neighbor in their cell or the
  adjacent ones; `analyze_pdf` decides layout-independent vector reloads
  before the first analysis instead of analyzing those pages twice; numeric
  panel evidence is computed once per line. 2,129 page results of 23
  documents (`analyze_pdf`, `extract` with OCR off, words) match 0.5.0 except
  IRS W-9 p1 (below).
- Skip reading-order work that cannot change a page. Region cuts for numeric
  panels and gutter columns no longer search sub-regions without the lines
  their evidence test needs, and reuse a sub-region search that the heading
  and whitespace splits both reach; the skipped work is bounded so the budget
  decision stays exact. Overprint candidates compare only repeated lines and
  curved-line detection only lines with three turned glyphs. In a separate
  run on the 12 documents these changes took `analyze_pdf` from 9.53 s to
  7.71 s (0.5.0: 11.25 s); 598 adversarial page results are unchanged too.
- Speed up OCR pages without changing results. The raster rule probe of OCR
  tables finds the ink runs of each pixel row in the bitmap's bytes instead of
  walking its pixels in Python, and the color and light text refinements ask
  PDFium for an image's metadata only when it decides something, once per page
  (for a scanned image the call takes about 64 ms). 992 OCR page results are
  unchanged; default `extract()` on the 12 documents went from 93.9 s to
  79.9 s in a separate run (nasa-eclipse -31%).
- Reuse the bundled OCR helper between recognitions. Each call used to start
  Python and load the language models (about 0.15 s). A helper now serves
  requests under the same deadline, output limit and process cleanup, gives
  each request the configuration of a new engine, and exits after 60 s idle;
  `PDFNORA_OCR_REUSE=0` restores one process per call. 121 recorded
  requests replayed in shuffled order returned identical bytes, and 377 OCR
  pages of 6 documents gave identical results in 21% less time
  (86.9 s to 68.6 s). With the OCR changes above, default `extract()` on the
  12 documents went from 127.6 s (0.5.0) to 82.8 s.
- Add editing on PDFium: `Document.insert_pdf` (merge), `new_page`,
  `delete_page(s)`, `move_page`, `tobytes`, `save(overwrite=False)`, and on
  `Page`: `set_rotation`, `insert_text` (`fontfile=` for non-Latin text),
  `insert_image`, highlight/underline/strikeout/squiggly/rect/circle/ink/note
  annotations, `annots()` and `delete_annot`. Positions are the extraction
  coordinates (visible top-left points, rotation included). Annotations are
  saved with appearance streams. Edits invalidate cached page results; page
  references raise `page_reference_stale` after structural edits. Sources of
  `insert_pdf` stay open with the document because PDFium may keep referring
  to their objects (closing them early crashed a save after merging IRS W-9).
- Read the wrapped instructions of a ruled native form band before the field
  labels beside them. 0.5.0 interleaved the IRS W-9 Part I text with the SSN
  and EIN labels; 213 form pages were compared and only W-9 p1 changed.
- Write merged cells of OCR tables as HTML `rowspan`/`colspan`, as native
  tables already were (the Korean dotted grade table kept only a pipe table).

## 0.5.0 — 2026-11-12

- Publish locally validated Windows x64 and Linux x86_64/aarch64 bundled-engine
  `cp310-abi3` wheels. Windows and Linux x64 were checked on Python 3.10–3.15;
  Linux ARM64 was checked on Python 3.12 under QEMU. Linux offline installs,
  actual English/Korean OCR, isolated CLI, strict ABI/package checks and 24
  engine/API comparisons passed. See the
  [release notes](docs/releases/0.5.0.md) and
  [Linux evidence](docs/linux-bundled-wheel-validation-2026-11-12.md).

- Restore author and affiliation marks and chemical subscripts detached from
  large text. The DINO author and TEMPO caption checks reached word LCS 1.0.
- Keep dense raster ink runs from splitting reading regions. TEMPO p7 now
  orders all six referenced region pairs correctly.
- Filter OCR stripes, impossible letter shapes and glyph mask artifacts.
  `ocr_noise_words_removed` reports a removal. The 102-page comparison showed
  148 fewer OCR tokens, with uncertain text and standalone punctuation retained.
- Complete sidebar, chart, table and poster regions across supported gutters.
  Samsung p12 improved from 14/15 to 15/15 region pairs, KDI p19 from 74/76 to
  76/76, IPCC p33 from 131/132 to 132/132 and the CERN poster from 422/467 to
  467/467.
- Read ruled native form fields row by row and keep margin notes contiguous.
  The IRS 1040 income section improved from 0.8265 to 1.0 word LCS.
  [Re-audit](docs/reading-order-reaudit-2026-11-12.md)

- Write a restored digit subscript of a capital letter plainly (`CO2`, `CH4`,
  `N2O`), as the line builder writes the formulas it keeps whole, so a page's
  characters no longer depend on which layout stage ran. Math scripts keep their
  `_{…}` markup. Fixes two IPCC p38 tests that already failed at `3983b65`, and
  re-pins four stale 2026-10-30 word hashes with an added A/B check of table side
  inference. Also fixes a ruby-page test broken by a correctly detected ruled
  table and a wall-clock OCR deadline test. [Record](docs/test-failures-2026-11-11.md).

- Give parallel workers in-memory input (bytes, streams) as one private
  temporary file that every worker reads lazily, instead of a pickled copy per
  worker; if the temporary directory is unusable, stream the bytes after each
  job header from one shared view. Isolated extraction spills in-memory input
  the same way, so the memory-limited child reads it lazily. kdi-outlook as
  bytes (22.4 MiB, workers=4, OCR off): bytes written to worker stdins
  93,897,138 to 4,390, peak process-tree RSS 446 MiB to 267 MiB.

- Stop the other workers at the first worker failure and raise that worker's
  own error. Before, every worker ran to the end and the lowest-index failure
  won; a fake 10 s case now returns in 0.19 s.

- Fail exports whose page renders alone exceed `max_total_pixels` with
  `total_pixel_limit_exceeded` before any output or page work, using page-tree
  sizes (6.4 ms for a 181-page document). This error now comes before output
  directory errors.

- Make the CLI's `--timeout` and `--memory-mb` imply `--isolated` (without it
  they were silently ignored) and add `--worker-timeout`. Invalid limits fail
  as `invalid_settings` before any password prompt. Report 12 more library
  error codes instead of `pdf_extraction_failed`; tests/test_cli.py checks that
  every code the library raises is reported or listed as unreachable.

- Build the C core without macro redefinition warnings on CPython 3.10-3.13
  headers (MSVC C4005, gcc). Add seeded differential fuzzing of every geometry
  and text entry point against the Python reference; it found four mismatches,
  now fixed: OverflowError for Settings counts beyond 2**63 and a signed
  overflow (both reachable through public Settings), a crash on negative glyph
  indices, a crash when `lines()` ran before `configure()`, and the sign of
  zero medians. `tools/native_sanitizer.py` runs the native tests under ASan
  and UBSan in Docker. [Record](docs/native-core-2026-11-11.md).

- Add tests/test_engine_parity.py: it compares the bundled engine with stock
  pypdfium2 (the same PDFium 156.0.8076.0) on 13 documents and 31 pages through
  8 APIs, text-only loads and 36 DPI exports included. Results are identical
  apart from the engine name. The manual release workflow also runs it on the
  bundled-engine wheels.

- Read the fragments of one visual row left to right, in Python and C: running
  headers such as `Bank of England … Page 4`, contents rows, table rows. On 818
  corpus pages 396 change order only (on 38 of them paragraph breaks move with
  the reordered fragments) and one more merges two paragraphs; text, tables,
  page kinds and column splits are unchanged on every page. Scores of the
  reading-order audit rose on 3 of its 21 reference pages (a fourth by 0.0002)
  and fell on none. [Details](docs/row-order-fix-2026-11-11.md).

- Speed up three stages with identical results (0 mismatches on 815 corpus
  pages, old and new code side by side): an exact rewrite of the
  duplicate-glyph pass, a bounds pre-check and a cheaper candidate loop in the
  visibility probe, and a bounds pre-check in the table-background filter.
  `extract()`: kdi-outlook -42%, ipcc-synthesis -17%, dinov2-v2 -16.5%;
  `analyze_pdf`: ipcc-synthesis -34%.
  [Details](docs/performance-changes-2026-11-11.md).

- Give identical results on CPython 3.10-3.15: float averages use a
  left-to-right sum, because Python 3.12's compensated `sum()` moved table
  coordinates in the last digit. `tools/check_python_versions.py` compares
  interpreters. Remaining difference: each Python release's Unicode database
  decides which newly assigned characters are printable.

- Skip, instead of erroring, tests whose real documents are absent from the
  git-ignored `.venv` cache (tests/cache_files.py; `PDFNORA_TEST_CACHE`
  pointed at an empty directory simulates a fresh checkout: 0 errors). Skip
  `test_text_extraction_does_not_load_pillow` when the interpreter preloads
  Pillow.

- Add audits of reading order, performance and Python 3.10-3.15 support:
  [reading order](docs/reading-order-audit-2026-11-11.md),
  [performance](docs/performance-audit-2026-11-11.md),
  [Python versions](docs/python-versions-2026-11-11.md).

- Read bounded process output while sending input, so full pipes cannot block
  each other. Share parallel-worker deadlines through process exit, reap partial
  launch failures and close descendant lifetime boundaries and pipes on all exits.
  Parallel workers now send JSON through the strict schema/DPI/page-assignment
  validator rather than returning pickled result objects.

- Invalidate line memo entries when glyph/row or raw-character arrays are replaced,
  including mapping corrections and coordinate changes. Rebuild upright lines for
  replaced prepared data and release stale prepared references after visibility
  filtering; preserve row sharing for unchanged table/layout analysis.

- Preserve automatic external-OCR fallback diagnostics on subsequent pages,
  native mapping repair and failed/timed-out attempts. Do not retry an already
  selected external engine after its exit code 77; distinguish unavailable native
  mapping runtime from an ordinary recognition failure.

- Make Document.settings and Page.number read-only so cached page analysis cannot
  silently use an earlier configuration or page identity. Change settings by
  opening another Document; select another page with doc[index].

- Select wheel ABI/platform tags from actual built artifacts. If the optional C
  extension cannot be built and PDFium is not bundled, produce a pure Python
  wheel; retain abi3 tags for successful stable-ABI C builds.

- Share the isolation deadline across input preparation, worker execution,
  result decoding and output publication. Refuse inconsistent worker DPI/pixel
  geometry and roll back owned output files on publication failure. Running
  parent stream/file operations are still not forcibly preempted.

- Keep small numeric subscripts in vertical native unit labels when their
  source slots are separated only by hidden/whitespace records. Require close
  same-direction vertical geometry and a smaller digit; bound gap inspection
  and preserve glyph indices, word coordinates and all source characters.

- Recover interior Latin glyphs mapped to nonprinting control codes only when
  source geometry, central painted ink and two agreeing object-image OCR
  variants support a unique 1-3 letter replacement with unchanged context.
  Share native-mapping budgets, retain opt-outs and preserve exact source slots
  and word coordinates; keep multi-character slots atomic at panel seams.

- Bound native and Python vector traversal by all page/Form objects, including
  text, images, null handles and empty Forms. Reserve a shared 100,000-object
  budget before child retrieval, stream Python children and reject negative
  counts or depth over 15. Discard partial rules with the existing complexity
  warning while preserving page text.

- Report full XFA forms as `unsupported_xfa` with
  `xfa_dynamic_content_not_extracted` instead of silently treating a static
  fallback as the form body. Keep fallback text/words and skip futile forced
  OCR; propagate the warning through native analysis, table and JSON APIs.
  Preserve ordinary AcroForms and static XFAF PDF pages.

- Separate verified native panel bodies, external annotations, axis strips and
  lower legends without splitting original source words. Use repeated physical
  horizontal rules and aligned numeric labels for inset plot boundaries; share
  a bounded evidence budget and report exhaustion while preserving text.

- Keep native labels whose baselines bend gradually as complete source lines
  when they contain both tilted and upright glyphs. Require complete source
  ownership and continuous monotone advances, retain original coordinates and
  bound the optional probe; do not add OCR or infer missing characters.

- Read consecutive lettered native figure panels within separate vector
  backgrounds in panel order. Keep headings with chemical subscripts, local
  side labels and complete source words across column seams; preserve exact
  glyph ownership and native/public word order without OCR or rendering.

- Keep native bar-plot grids from splitting vertical labels into table cells.
  Require four separated source-contiguous labels plus three physical linear
  numeric axis ticks, preserve exact glyph ownership and share the bounded
  grid-word evidence budget. Retain tables on incomplete or exhausted evidence.

- Keep ruled plot grids out of native table output when physical strokes split
  at least four whole words with continuous source records over three rows and
  two separated rules. Reuse exact
  cell glyph ownership, preserve text as prose and bound the optional evidence
  stage; keep merged cells and uncertain grids unchanged.

- Remove nearby repeated native source lines only after exact inactive/restored
  pixel comparisons. Probe character-per-object exports as one group, retain a
  complete matching copy, restore every attempted object on failure and share
  the existing render/pixel deadline. Apply the same cleanup to native analysis,
  table extraction and public words without adding OCR.

- Recover missing outer sides of native table bands from repeated aligned rows
  and complete interior dividers, including middle-only side-rule anchors.
  Keep table header columns and row labels together within the stage work limit.

- Render evidenced merged tables with HTML row/column spans in Markdown and
  avoid repeating covered slots in plain text. Preserve rectangular rows, cell
  coordinates and real empty fields; retain ambiguous overlapping layouts.

- Keep broad opaque fill backgrounds from cutting native form labels into
  unrelated table cells; require repeated crossing text and preserve separately
  owned strokes. Add untouched official IRS/USCIS forms to the web audit.

- Re-read verified raster plot axis labels in bounded strips, independently
  confirm enlarged subscript ink, and preserve original word coordinates and
  label order. Exclude repeated pixel-proven axis stems mistaken for letters;
  share the region retry budget and retain uncertain or occluded characters.

- Recover scans stored as multiple small image tiles, including tiles below a
  native text body. Bound raster probing work and preserve its warnings.
- Replace the native median's quadratic equal-value partitioning with bounded
  three-way selection; preserve separate rows of very small native text.
- Check stretched image render sizes and annotation appearance budgets before
  allocating. Bound annotation traversal, binary-stream reads and asset queues.
- Correct evidenced raster quarter turns, skew and gray speckle noise within
  the shared OCR deadline and pixel budget; retain original-page coordinates.
  Preserve Korean spaces, numeric fragments, table codes and public word order.
- Recover uniformly rotated native prose and multi-column reading order without
  rasterization or OCR. Preserve native side stamps when composing scanned bodies.
- Normalize unusually small or large native coordinate units before duplicate
  filtering and layout. Keep public text, word and table coordinates on the original page.
- Detect uniformly quarter-turned native tables, including sparse cells and
  nonzero CropBox origins, using the same reading frame for glyphs and vector rules.
- Replace page-width-sized prose-column arrays with a sparse boundary sweep;
  text-only extraction no longer allocates a grid proportional to physical page width.
- Add web-published report, slide, poster and scan audits, including a paired
  original PowerPoint/PDF. Preserve expanded hyphen aliases as one visible mark,
  separate large slide-title bands from tables, and group repeated vector panels.
- Recover horizontally ruled tables when repeated short-cell alignment supports
  their missing verticals; retain ambiguous blank/merged columns as prose.
- Use automatic OCR segmentation for dense continuous figure/photograph content
  instead of forcing the texture through a single-paragraph recognizer.
- Clip partially visible native glyphs to page bounds without discarding their
  visible text, and preserve reconstructed native paragraphs when adding OCR labels.
- Confirm uncertain low-resolution word proposals against two resampled line
  crops with unchanged surrounding tokens, within the existing retry budgets.
- Reuse exact reconstructed line ownership for hybrid prose word output, keeping
  overlapping native/OCR boxes from exchanging words between blocks.
- Recheck evidenced native ligature mapping failures from the original text
  object's pixels, requiring two agreeing OCR variants and unchanged surrounding
  characters. Share OCR limits and mark corrected blocks as hybrid.
- Build native table word output with the cell's own glyph grouping, preserving
  chemical subscripts and the same order as the cell text.
- Exclude native text painted over by later opaque rectangles only after
  checking the final cropped pixels; keep visible text and incomplete probes.
- Apply bounded visibility checks and final regional reading order to native
  analysis too. Reload sparse, overpaint and repeated-panel candidates with
  vector geometry while retaining text-only parsing for ordinary prose.
- Compare uncertain occlusion crops with their source text object inactive and
  restored, so unrelated chart/label ink does not retain fully hidden glyphs.
  Share render, pixel and time budgets; restore page state on probe failures.
- Use sparse OCR for thin connected graphics on white pages. Recover repeated
  plot-axis regions and preserve each plot's tick-row order, including tall OCR
  boxes. Recheck ambiguous short legend codes with repeated code families and
  two agreeing pixel crops inside the existing region budgets.
- Make word extraction reuse final prose and cell ownership on both cold and
  cached calls, avoiding a second layout that can reorder or repeat characters.
- Skip OCR subprocesses for uniform scans; retain valid initial text when an
  optional geometry retry fails and flag uncertain orientation explicitly.
- Add an independent, single-core adversarial corpus, resource controls and
  regression tests. See [the initial audit](docs/adversarial-review.md) and
  [the follow-up](docs/quality-hardening-2026-10-29.md) for measurements,
  limitations and reproducible raw results.

### Offline OCR packaging (implemented 2026-10-28)

- Include Korean and English OCR in a normal pip installation: require the
  tesserocr native-runtime wheel and ship both official tessdata_fast models,
  their original license, provenance and SHA-256 values in wheel and sdist.
  Default to `kor+eng`, without external executable setup or runtime downloads.
- Run the pip OCR runtime in the existing bounded subprocess protocol, preserving
  deadlines, pixel limits, one CPU thread, word coordinates and refinement.
  Retain explicit engine/data overrides and reuse an existing system engine if
  the native dependency cannot load, with a diagnostic warning.
- Remove raster grid lines for bilingual scan-only tables while preserving
  contextual OCR of mixed native Korean report pages. Re-read low-confidence
  digit/pipe script confusions from their pixels with confidence-gain gates;
  short numeric values remain unchanged.
- Preserve real-document label and typewriter repairs with the new runtime:
  require strong pixel evidence for Latin-looking Korean cells and matching
  resampling variants for small-confidence-gain Latin repairs. Both variants
  count toward the existing 64-frame, pixel and time budgets.
- Verify default bilingual OCR with an empty PATH and invalid external data
  path, including isolated extraction and packaged language-data integrity.

## 0.4.2 — 2026-10-28

- Re-read low-confidence Korean grid cells independently of neighboring text
  and rules, using a bounded TIFF batch and the original pixels. Restored the
  report's header and stage labels without substituting reference answers.
- Kept long dotted dividers even when nearby letter stems share their raster
  position; partial row endpoints keep body dividers out of merged headers.
- Re-read low-resolution Latin words below 95 confidence with neighboring
  whitespace included. This recovers ink clipped from the original word box.
  One-letter repairs require at least 93 confidence and a 3-point gain; their
  original coordinates, punctuation and line placement are preserved.
- Added negative controls for numeric changes, unrelated labels, punctuation,
  high-confidence text, batch size, time/pixel budgets and failed retries.
  Published repeated real-document results and actual source crops.

## 0.4.1 — 2026-10-28

- Repaired open-sided shaded tables by continuing outer header borders only
  through rows supported by internal rules. Adjacent notice boxes stay separate.
- Reconstructed ruled OCR tables from vector or bounded raster geometry and
  original OCR word coordinates. Accepted cells become an atomic table before
  the following heading; assigned words occur once. Forced OCR never borrows
  native table text. `find_tables()` and `get_text("words")` share cached results.
- Preserved form sections without exhausting THR's depth budget one divider at
  a time; wide instructions no longer act as spanning headings over side labels.
  Native form text and words complete the instructions before reading fields.
- Allowed image-grounded retries to restore missing numeric separators only
  when every digit is unchanged, and to repair punctuated numeric/Latin errors.
  At most 64 lowest-confidence crops are retried within the existing deadline.
- Added regression coverage for actual observed failure patterns and retained
  original real-document outputs for before/after comparison. Recognition errors
  in some Hangul/table labels and degraded typewritten letters remain documented.

## 0.4.0 — 2026-10-27

- 2026-10-28 follow-up: replaced README toy examples with attributed public Korean
  reports, IRS forms and an archival NBS scan. Published actual output-coordinate
  reading paths, per-document/per-page timings, raw results and observed failures.
  Fixed wide typewritten punctuation spaces being mistaken for column gutters;
  194 tests and all 29 synthetic PDFs across three runs pass after the change.
- Added lazy local Tesseract OCR for scans without a usable native text layer,
  with native-text masking, adaptive segmentation, scan-resolution/pixel caps,
  one CPU thread, per-page deadlines, word coordinates and page-local caching.
- Adapted the owner's True Human Reading design for OCR/complex pages: divider
  zones, spanning headers, center-based overlapping columns, border panels,
  number/title fragments, atomic table/image blocks and zone-completion checks.
  OCR blocks expose `source`, `reading_order`, `reading_zone_path`; diagnostics
  expose `reading_order_strategy`. These are additive schema-1 fields.
- Added `extract_isolated()` / `extract(..., isolated=True)` and CLI options:
  PDF opening stays in the child, with wall-clock deadlines, memory budgets,
  process-tree termination, bounded JSON IPC and staged, transactional exports.
- Added reproducible synthetic OCR/resource measurements and failure regression
  tests. Tesseract/models remain optional and are not bundled or downloaded.
- Self-audit fixes: long native headers no longer suppress a scanned body; lazy
  object/geometry probes preserve the text-only path for small logos and covered
  scans, including images inside Form XObjects. Rebuild OCR lines from word boxes
  to split merged columns and rejoin fragmented sentences. Complete horizontal
  zones before moving between panel rows, and deduplicate thick panel borders.
- Low-resolution small print can receive bounded 2x Bicubic preprocessing before
  the initial OCR call; it retains a low-resolution warning. Korean automatic mode
  recognizes words with PSM 6 and delegates columns to THR, avoiding the severe
  vertical-fragment errors observed with PSM 3. Explicit PSM choices are honored.
- Added optional image-grounded refinement (`ocr_refine=True`, CLI
  `--no-ocr-refine` to disable): low-confidence word crops are recognized together
  in at most one extra subprocess within the original OCR deadline, 64-word and
  pixel budgets. Word coordinates are preserved and changes require a confidence
  gain and script/edit guards. Low-resolution periods/commas and Hangul spacing
  are checked against pixels; no evaluation labels or replacement dictionary are
  consulted. Refinement failures keep original text and report a diagnostic.
- Expanded accuracy audit to 29 synthetic regression PDFs, including real commas,
  locale-specific numeric separators and Latin acronyms in Korean prose. All 29
  match original body text (case, punctuation and word spaces, line breaks
  normalized) in three runs each. This is a scoped regression result, not an OCR
  correctness guarantee for arbitrary documents.
- Added reproducible README crops paired with actual OCR/table output, and a
  four-panel THR path overlay generated from extracted block coordinates, order
  indices and hierarchical zone paths. Replaced migration snippets with method
  summaries and documented installation of the current source version.

## 0.3.4 — 2026-10-21

### Fixed

- `Settings(worker_timeout=)` removes what the workers had already written. Page images
  and embedded images written before the deadline stayed in the output directory, because
  only workers that crashed had their files collected; the test passed only because its
  0.01 s deadline came before any file was written. An interrupt (Ctrl+C) during
  `extract(workers=N)` now cleans up the same way.
- Borderless tables no longer hold an empty row between every two text rows: a gap between
  two text rows now gets one rule in its middle instead of one at each side. Words, their
  order and the table boxes do not change.
- A file PDFium parses but finds no pages in (an empty page tree, or the Brotli-compressed
  PDF 2.0 file of the pdf.js corpus) stayed open after `pdf_open_failed`: its memory and
  its file handle were not released, and on Windows the file could not be deleted until
  the process ended. The document is now closed again, with either engine.
- The order of blocks depended on `dpi`. Tables and images were placed among the
  paragraphs by their rounded pixel positions at the DPI asked for, so two images whose
  tops are a fraction of a point apart could change places between 96 and 150 DPI. They
  are now placed by their positions at 96 DPI whatever the DPI; `dpi` changes only pixel
  boxes and image sizes, and results at the default 96 DPI are unchanged.

### Added

- Merged cells: `Table.cells`, `Block.cells` and JSON `blocks[].cells` list each cell
  (`TableCell`) with `row`, `column`, `row_span`, `column_span`, `text` and `bbox`. `rows`
  stays the rectangular view. Empty cells, positions a merged cell covers and positions no
  cell covers are now told apart. On the 9 benchmark documents, 977 of 1,656 tables have
  merged cells (10,500 in all). `schema_version` stays 1: the field is new, nothing changed.
- `Page.find_tables()` returns a `TableList`: still a tuple of tables, plus `warnings` that
  tell "no tables" from "tables not extracted" (work limits, clipped tables, rotated or
  vertical text, a failure). `find_tables(strict=True)` raises `ValueError` with the first
  warning instead.
- Ruled and borderless tables on one page. Borderless tables are looked for in the bands
  above, below and between ruled cells; before, any ruled cell on a page turned borderless
  detection off. Beside ruled cells a candidate must not be crossed by a vertical rule and
  must fill at least 40% of its grid: on the 2,392 pages of the 18 real documents and the
  pdf.js corpus every candidate seen there was a diagram or prose set in short runs, and no
  table result changed.
- `benchmarks/tables.py`: table accuracy against known answers, with detection, structure
  and cell scores kept apart and missed tables counted, never left out. A built-in synthetic
  set (0.3.4: 1.0 on all 8 tables; 0.3.3: recall 0.875, structure 0.5, cells 0.72) and a
  folder format for labelled documents, scored per document family and split.
- `extract(output_dir, document_files=False)` (also `Document.extract`) writes the page and
  image files without `document.json` and `document.md`, for callers that use the returned
  result. A service can then export images through the public API alone: an IDP helper
  that used the package internals for this gives byte-identical results and files on 18
  real documents and 675 of the 678 pdf.js files this way (the other 3: an error code, and
  2 files whose missing font PDFium substitutes with different widths in the first
  document of a process than in later ones, whichever helper runs first).

### Changed

- Calls on one `Page` object share their work: glyphs, lines, table detection and results
  are computed once, whatever the order of the calls. `words`, `text`, `find_tables()` and
  `markdown` on every page of the 9 benchmark documents: 89.9 s to 34.3 s of CPU.
  `extract()` takes the same time as before.
- `document.json` is written page by page with a running byte count, so the whole JSON is
  never built in memory: writing the 940-page document's JSON peaks at 1 MiB instead of
  69 MiB, at the same speed and with the same bytes. Past `max_json_bytes` it stops at once.
- Worker results count against `max_json_bytes` while they are read; past it the workers
  are stopped and `output_limit_exceeded` is raised, instead of buffering any amount.
  Results travel at 33-50% of their JSON size, so results within the JSON limit pass.
- CLI: a leftover pdfminer logger setting is gone.

## 0.3.3 — 2026-10-20

### Changed

- One wheel per platform: the native core uses only CPython's stable ABI (`Py_LIMITED_API`
  3.10), so each release has 5 `cp310-abi3` wheels instead of 30, and they also run on
  Python versions released later. cibuildwheel builds each once and tests it on 3.10-3.15.
  The core's types are heap types now, and outside the full API it takes CPython's
  character classes from the running interpreter's `str` methods (cached per code point),
  so results stay identical to the pure-Python path. `tools/install_wheel.py` picks abi3
  wheels for any later CPython.
- Wheels are no longer committed to the repository; they are on the release pages only
  (`tools/install_wheel.py` takes the one a machine needs). `wheels/0.3.1/` is removed
  from the tree, and since 2026-10-20 from the history as well.

## 0.3.2 — 2026-10-20

### Fixed

- Tables no longer depend on which pages were read before. Vector paths were cached by
  shape (segment count, size, transform and end points), so a path with the same frame
  but different inner rules took the cached rules of another path, in the same document
  or on the same page: `doc[1].find_tables()` could return page 0's columns. Every path
  is now read in full, and the native core reads paths without a Python call per
  segment. On the 9 benchmark documents (2,006 pages) results equal reading every path
  without the cache; compared with 0.3.1, no table text changed there and table boxes
  moved by at most 0.001 pt on 307 pages.
- Table detection has work limits besides the segment budget: 100,000 rule crossings and
  4 million steps per stage (crossing tests, cell search, glyph assignment) per page.
  A 13 KB PDF drawing a 1000 x 1000 grid on one page took 40 s and 780 MB; it now gives
  up after about 1 s with `vector_graphics_too_complex_for_tables`. Segments of single lines now
  count against the segment budget too. The real documents stay 8 to 22 times below
  every limit. Borderless detection over the limits warns `text_too_complex_for_tables`.
- `extract(workers=N)` reads worker results with only pdfnora's result classes
  available, and workers report errors as plain (kind, message) strings, so a worker whose
  PDF parser was subverted can no longer run code in the calling process through pickle.

### Performance

- `extract()` with tables takes 45% less CPU time over the 9 benchmark documents (46.4 s
  to 25.4 s, median of 3; every document faster, 0.27x-0.82x), from reading vector paths
  in the native core and no longer keeping the path cache alive.

### Added

- `pdfnora.engine_info()`: version, engine, and whether the bundled engine, the native
  core and the text-only parser are in use, as plain data for health checks.
- `Settings(worker_timeout=seconds)`: a deadline for `extract(workers=N)`. Past it the
  workers are stopped, the call's files removed and `TimeoutError("worker_timeout")` raised.

- `tools/install_wheel.py`: downloads and installs only the wheel that fits the running Python,
  operating system and CPU (with the glibc or macOS version), from the GitHub release or from a
  local folder of wheels. Standard library only; the download is checked against the SHA-256
  that GitHub reports, and the token (`GH_TOKEN`) is not sent on to the storage host that
  downloads redirect to.
- The 0.3.1 release wheels were kept in `wheels/0.3.1/` for a while (excluded from the
  sdist); 0.3.3 removed them, and on 2026-10-20 they were removed from the history.

## 0.3.1 — 2026-10-17

### Performance

- `import pdfnora` takes about a third less time (191 ms to 130 ms on Windows, median
  of 5; PyMuPDF 113-165 ms on the same machine). The engine's BSD check called
  `platform.system()`, which queries WMI on Windows, and Pillow was imported with the
  package although only renders and images need it. Text extraction no longer loads
  Pillow at all.
- Export: images are named from PDFium's pixel buffer, so an image repeated on many
  pages is recognised before it is converted or copied, and bitmaps that Pillow already
  converted are no longer copied a second time. 8% less time over the 9 benchmark
  documents (9% on the 940-page one), with byte-identical files, Markdown and JSON apart
  from the image file names.

### Changed

- The hash in `image-<sha256>.png` names is taken over the image's pixels as PDFium
  delivers them (channel order included), so names differ from 0.3.0 for the same image.
  Embedded JPEG names are unchanged.
- Engine archives attached to releases are `.tar.gz` and carry `key.txt`, the inputs the
  engine was built from; the release workflow reuses such an engine when its cache has
  expired. CI runs fewer Windows and macOS jobs and skips documentation-only pushes.
- A weekly workflow (`engine-update.yml`) opens an issue when pdfium-binaries publishes a
  PDFium build newer than the engine's, saying whether the pdfnora patch still applies and
  what changed in the public API. The update procedure is in `pdfium/README.md`.

## 0.3.0 — 2026-10-17

pdfnora becomes a self-contained library with its own PDF engine.

### Added

- **Own PDF engine.** pdfnora ships the pdfnora engine: PDFium 156.0.8076.0 built
  with `pdfium/pdfnora-text-extraction.patch`, with its Python binding layer in
  `pdfnora._pdfium` (pypdfium2 5.14.0's bindings and helpers under a private package
  name, regenerated by `tools/vendor_pdfium.py`; licenses in
  `pdfnora/_pdfium/licenses`). Installations without it run on an installed pypdfium2,
  with identical results. `PDFNORA_ENGINE=bundled|pypdfium2` chooses explicitly.
- **Wheels with the engine** for Windows x64, Linux x86_64 and aarch64 (glibc 2.17+)
  and macOS arm64 and x86_64, for CPython 3.10 to 3.15. They depend on Pillow alone;
  pypdfium2 is required only by installs without a bundled engine (the sdist, other
  platforms). `.github/workflows/release.yml` builds the engine for each platform with
  pdfium-binaries' build steps plus the pdfnora patch, builds and tests the wheels with
  cibuildwheel, and attaches wheels, sdist and engine archives to a GitHub pre-release.
  `setup.py` bundles an engine only with bindings generated for the same platform
  (`tools/vendor_pdfium.py` records it), and `PDFNORA_ENGINE_BINARY` names the binary.
- Optional native layout core `pdfnora._native` (C, built by `setup.py` when a compiler
  is available): the per-character loop, visual rows, lines and words, column split, type
  sizes and paragraphs. It mirrors the Python code operation by operation and gives
  identical results (696 test files, 3,313 pages, and `tests/test_native.py`); without it,
  or with `PDFNORA_PURE_PYTHON=1`, the pure-Python code runs. Glyphs from it stay out
  of the cyclic garbage collector.
- Support for a PDFium built with `pdfium/pdfnora-text-extraction.patch`: text-only
  parsing (no path, clip, color or line-style work, image data left in the file until
  read), glyph box, width and Unicode caches for fonts, number operands converted only
  when read, `TJ` arrays without per-element objects, and fewer bidi passes per text run.
  It is detected at run time and used only for page loads that serve text alone
  (`analyze_pdf`, `Page.get_text("words")`, `extract(tables=False)` without renders or
  images). See `pdfium/README.md` for the patch, its build and its verification.

### Changed

- `DocumentResult.engine_version` names the engine in use, for example
  `pdfnora-pdfium 156.0.8076.0:pdfnora-text-extraction@pdfnora` or `pypdfium2 5.14.0`,
  instead of the bare pypdfium2 version.
- Dependencies are declared by `setup.py` (`dependencies` is dynamic in `pyproject.toml`):
  `Pillow>=10.0`, plus `pypdfium2>=5.0,<6` when the build bundles no engine.
- Copyright holder: Aminoragit.

### Performance

- Single-process text-only extraction on the 9 benchmark documents, as multiples of PyMuPDF
  `get_text()`'s CPU time (median of 5 runs): 3.1x before this release, 2.6x for the
  pure Python path, 1.3x with the native core on pypdfium2, and 0.56x with the bundled
  pdfnora engine (each document as fast as PyMuPDF or faster), with identical output
  throughout. Extraction with tables is 10.7x faster than PyMuPDF's `get_text()` +
  `find_tables()` and export 3.7x (23x and 10.5x with `workers=8`).
  - Pages are flattened only when an annotation appearance can add text. Links,
    highlights, popups and drawn shapes are read as they are; the safety check had loaded
    each such page three times (about 15% of the time on a 651-page file with highlights).
  - Per-character PDFium calls skip ctypes argument conversion, and glyph angles are
    requested only where the answer can change the result. Square CJK glyphs had needed
    one angle call each.
  - Line building reuses each visual row's gaps and finished lines across layout passes;
    rows without a wide gap become one line without a per-glyph scan.
  - `analyze_pdf` reads local files through a copy-on-write memory map instead of a system
    call per block.
  - Text-only page loads call PDFium directly instead of going through pypdfium2's page and
    text-page objects, which registered and finalized each one.
  - Lines from the native core keep their words as runs of one glyph array instead of a
    tuple per word. The collector no longer scans hundreds of thousands of word tuples:
    about 3% faster, and a third of the collections on a 940-page file.

### Fixed

- Annotation shapes without text (highlights, reviewers' rectangles and circles) were drawn
  into the page before table detection and could produce spurious tables or split table
  rows. Pages whose annotations add text (filled forms, free text, stamps) are still read
  in place.
- On one-column pages a short block below a table that did not overlap it horizontally
  (a heading after a centred table, a footnote) was read before the table. Such blocks now
  follow it; blocks beside a table keep their place (45 of 3,315 test pages changed, each
  with fewer out-of-order blocks).
- Text extraction crashed the interpreter (stack overflow) on Python 3.10 when a PDFium
  text function had been replaced by a `unittest.mock` object: the native fast paths cast
  it with `ctypes.cast`. Only ctypes functions are cast now; anything else takes the
  Python path.
- `extract(output_dir)` and `pdfnora -o` failed with a generic error when the output
  directory's parent did not exist. Missing parents are now created, and removed again if
  the export fails; a path through a file is reported as `invalid_output_directory`.

## 0.2.0 — 2026-10-14

Adversarial review release: speed, robustness and accuracy fixes, and fewer dependencies.

### Breaking changes

- `pdfplumber` (and with it pdfminer.six, cryptography, charset-normalizer) is no longer a
  dependency. Tables are detected natively from PDFium vector paths. On the review corpus,
  459 of 461 tables match pdfplumber's, with 99.05% identical cells (99.9% excluding
  private-use symbol glyphs, which are now dropped).
- Dependencies are version ranges (`pypdfium2>=5.0,<6`, `Pillow>=10.0`) instead of exact pins.
- `Pixmap.save()` follows the file extension (`.png`, `.jpg`, `.webp`, ...); an unknown
  extension raises `unsupported_image_format` instead of writing PNG data under any name.
- Default limits fit large documents: `max_pages` 10,000 (was 500), `max_pdf_bytes` 1 GiB,
  `max_total_pixels` 10 billion, `max_images` 100,000, `max_output_chars` 64 million.
  The JSON size limit is the new `Settings.max_json_bytes` (256 MiB).
- Embedded JPEG images are exported unchanged as `image-<sha256>.jpg`; other images stay PNG.
  PNG names now hash the pixels instead of the encoded file.

### Fixed

- Concurrent use from threads deadlocked, raised access violations or aborted the
  interpreter (PDFium is not thread-safe). All PDFium calls are now serialized.
- Two-column pages lost every line level with a full-width row (up to 25% of a page's text).
- A PDF that PDFium repairs (for example a damaged xref table) failed entirely because
  pdfminer could not parse it.
- Images inside Form XObjects (logos, headers, imported pages) got bounding boxes in the
  form's own coordinate space.
- Page titles depended on the DPI (the threshold was in pixels).
- Text-only calls on very large pages failed with `page_pixel_limit_exceeded` although
  nothing was rendered.
- The CLI printed pdfminer parser warnings on stderr, which is documented as JSON only.
- A failed export could mask its own error if the output directory was no longer empty.
- Short pages (labels, banners, tickets) lost all text: glyphs taller than a fifth of the
  page height were discarded. Glyph sanity bounds now use the page's longer side.
- Text between a table's frame and its cell grid was dropped, and overlapping cells repeated
  text. Each glyph now lands in exactly one table cell or in the running text.
- Rotated glyphs (arXiv margin stamps, vertical axis titles) were spliced into horizontal
  lines character by character. They now follow the page's text as whole paragraphs;
  glyphs turned one by one on a level baseline (some producers' italics) stay in place.
- Very large glyphs on tiny pages were discarded; glyphs up to an inch tall are now kept.
- One unloadable page, an empty CropBox, or one oversized or undecodable image failed the
  whole document (raw `PdfiumError` in two cases). These now skip the item with a warning:
  `page_load_failed` (kind `unreadable`), `page_not_rendered`, `image_skipped_pixel_limit`,
  `image_extraction_failed`. An empty CropBox falls back to the MediaBox, then US Letter.
- Content-order pages no longer emit control codes or private-use icons.
- A worker process that died could leave its files in the output directory; files named
  like this call's assets are now removed with the rest.
- Headings, captions and footnotes merged into neighbouring paragraphs. A change of type
  size between lines now starts a new paragraph (text and order are unchanged).

### Added

- Pages with `/Rotate` whose text reads upright on screen get full reading order and table
  detection (previously every rotated page fell back to raw content order). Vertical,
  sideways and right-to-left text keep PDFium's content order
  (`unsupported_text_direction` / `unsupported_rotation`).
- `extract(..., workers=N)` processes pages in N worker processes (no
  `if __name__ == "__main__":` guard needed); CLI `--workers`.
- Input from bytes or binary streams: `open(data)`, `open(stream=data, filetype="pdf")`,
  `extract(data)`.
- PyMuPDF-style `page.get_text("blocks")` and `page.get_text("words")`,
  `doc.metadata`, `doc.get_toc()`, `doc.name`, `Pixmap.tobytes()`.
- `Block.rect`: block bounds in DPI-independent points.
- Warnings `table_detection_failed`, `vector_graphics_too_complex_for_tables`,
  `text_direction_not_supported`, `text_direction_tables_not_extracted`.
- Test suite (pytest) and CI on Linux, Windows and macOS for Python 3.10–3.15.
- `benchmarks/speed.py` (timings against PyMuPDF on your own files),
  `benchmarks/reading_order.py` (synthetic ground truth, including three columns) and
  `benchmarks/conservation.py` (no lost or repeated text on your own files).
- Pages with three or more prose columns get reading order (kind `multi_column`) instead
  of falling back to row order; tables of short cells keep row order.
- Filled form fields and text annotations are read in place. Flattening happens in a second
  open copy and is used only when every original character survives (PDFium flattening can
  lose font encodings). PyMuPDF appends such values at the end of the page text.
- `extract(tables=False)` and CLI `--no-tables` skip table detection for the fastest plain
  text; combine with `workers`.
- Verified on the mozilla/pdf.js test corpus (678 files): no crashes or hangs, the same
  665 successes as raw PDFium.

### Performance

- On 9 real documents in total: text plus tables 7.1x faster than PyMuPDF
  `get_text()` + `find_tables()` (20x with `workers=8`), export 3.6x (13x). The 29-page
  file that exceeded a 120 s limit takes 2.6 s (76.9 s in 0.1.0). Vector path shapes
  repeated across pages are read once. Single-process text-only extraction stays about
  3x slower than PyMuPDF because reading order is analysed in Python;
  `extract(tables=False, workers=8)` narrows that to 1.3x in total.
- Layout analysis reuses visual rows and per-fragment words across passes and builds word
  boxes on demand. On Windows a page's character codes are read in one PDFium call, and
  glyph angles are only requested where a turn is geometrically possible.
- PNG export uses zlib level 3 (about 3.5x faster than level 6 for ~1% larger files) and
  encodes and writes on background threads.

## 0.1.0

- Initial extraction of the PDFium/pdfplumber pipeline into a standalone package.
