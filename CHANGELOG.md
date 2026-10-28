# Changelog

## 0.5.0 — 2026-10-28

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
- `extract(workers=N)` reads worker results with only sailing_pdf's result classes
  available, and workers report errors as plain (kind, message) strings, so a worker whose
  PDF parser was subverted can no longer run code in the calling process through pickle.

### Performance

- `extract()` with tables takes 45% less CPU time over the 9 benchmark documents (46.4 s
  to 25.4 s, median of 3; every document faster, 0.27x-0.82x), from reading vector paths
  in the native core and no longer keeping the path cache alive.

### Added

- `sailing_pdf.engine_info()`: version, engine, and whether the bundled engine, the native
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

- `import sailing_pdf` takes about a third less time (191 ms to 130 ms on Windows, median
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
  PDFium build newer than the engine's, saying whether the sailing patch still applies and
  what changed in the public API. The update procedure is in `pdfium/README.md`.

## 0.3.0 — 2026-10-17

sailing_pdf becomes a self-contained library with its own PDF engine.

### Added

- **Own PDF engine.** sailing_pdf ships the sailing engine: PDFium 156.0.8076.0 built
  with `pdfium/sailing-text-extraction.patch`, with its Python binding layer in
  `sailing_pdf._pdfium` (pypdfium2 5.14.0's bindings and helpers under a private package
  name, regenerated by `tools/vendor_pdfium.py`; licenses in
  `sailing_pdf/_pdfium/licenses`). Installations without it run on an installed pypdfium2,
  with identical results. `SAILING_PDF_ENGINE=bundled|pypdfium2` chooses explicitly.
- **Wheels with the engine** for Windows x64, Linux x86_64 and aarch64 (glibc 2.17+)
  and macOS arm64 and x86_64, for CPython 3.10 to 3.15. They depend on Pillow alone;
  pypdfium2 is required only by installs without a bundled engine (the sdist, other
  platforms). `.github/workflows/release.yml` builds the engine for each platform with
  pdfium-binaries' build steps plus the sailing patch, builds and tests the wheels with
  cibuildwheel, and attaches wheels, sdist and engine archives to a GitHub pre-release.
  `setup.py` bundles an engine only with bindings generated for the same platform
  (`tools/vendor_pdfium.py` records it), and `SAILING_PDF_ENGINE_BINARY` names the binary.
- Optional native layout core `sailing_pdf._native` (C, built by `setup.py` when a compiler
  is available): the per-character loop, visual rows, lines and words, column split, type
  sizes and paragraphs. It mirrors the Python code operation by operation and gives
  identical results (696 test files, 3,313 pages, and `tests/test_native.py`); without it,
  or with `SAILING_PDF_PURE_PYTHON=1`, the pure-Python code runs. Glyphs from it stay out
  of the cyclic garbage collector.
- Support for a PDFium built with `pdfium/sailing-text-extraction.patch`: text-only
  parsing (no path, clip, color or line-style work, image data left in the file until
  read), glyph box, width and Unicode caches for fonts, number operands converted only
  when read, `TJ` arrays without per-element objects, and fewer bidi passes per text run.
  It is detected at run time and used only for page loads that serve text alone
  (`analyze_pdf`, `Page.get_text("words")`, `extract(tables=False)` without renders or
  images). See `pdfium/README.md` for the patch, its build and its verification.

### Changed

- `DocumentResult.engine_version` names the engine in use, for example
  `sailing-pdfium 156.0.8076.0:sailing-text-extraction@sailing` or `pypdfium2 5.14.0`,
  instead of the bare pypdfium2 version.
- Dependencies are declared by `setup.py` (`dependencies` is dynamic in `pyproject.toml`):
  `Pillow>=10.0`, plus `pypdfium2>=5.0,<6` when the build bundles no engine.
- Copyright holder: Aminoragit.

### Performance

- Single-process text-only extraction on the 9 benchmark documents, as multiples of PyMuPDF
  `get_text()`'s CPU time (median of 5 runs): 3.1x before this release, 2.6x for the
  pure Python path, 1.3x with the native core on pypdfium2, and 0.56x with the bundled
  sailing engine (each document as fast as PyMuPDF or faster), with identical output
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
- `extract(output_dir)` and `sailing-pdf -o` failed with a generic error when the output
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
