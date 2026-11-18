# User guide

[← README](../README.en.md) · [Benchmarks](benchmarks.en.md) · [한국어](guide.md) · **English** · [简体中文](guide.zh-CN.md) · [日本語](guide.ja.md)

- [Installation](#installation)
- [Export output](#export-output)
- [API](#api)
- [CLI](#cli)
- [Concurrency and workers](#concurrency-and-workers)
- [Reading order](#reading-order)
- [Diagnostics and warnings](#diagnostics-and-warnings)
- [Limitations and limits](#limitations-and-limits)
- [Development](#development)
- [License](#license)

## Installation

CPython **3.10–3.15**. Not yet on PyPI.

Install **0.6.0** with one command. pip also installs the OCR runtime and Korean/English data; default recognition works offline.

```bash
python -m pip install "git+https://github.com/sailingstone-io/sailing_pdf.git@main"
```

Automatic installation supports Windows x64, Linux x86_64/aarch64 (glibc 2.27+), and macOS 15+ (Intel/Apple silicon), based on the OCR dependency's prebuilt wheels. Windows ARM64, 32-bit systems and older OS versions are outside this automatic-installation matrix. The `0.3.4` filenames and platform tags below describe previous releases.

### Release wheels

Download the wheel for your platform from the [GitHub releases](https://github.com/sailingstone-io/sailing_pdf/releases) (SHA-256 on the release page) and install it. Wheels are not kept in the repository.

| Platform | Tag in the file name |
| --- | --- |
| Windows x64 | `win_amd64` |
| Linux x86_64 · aarch64 (glibc 2.17+) | `manylinux_…_x86_64` · `manylinux_…_aarch64` |
| macOS Apple silicon · Intel | `macosx_…_arm64` · `macosx_…_x86_64` |

From 0.3.3 on there is one wheel per platform (`cp310-abi3`), for CPython 3.10 and every later version (tested on 3.10–3.15); up to 0.3.2 there is one per Python version (`cp312-cp312` is for 3.12 only).

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
python -m pip install sailing_pdf-0.3.4-cp310-abi3-win_amd64.whl
```

### Only the wheel you need: `tools/install_wheel.py`

It reads the running Python's version, the OS and the CPU (and the glibc or macOS version) and downloads and installs **just the one** matching wheel. It uses only the standard library, so it runs on a bare Python, and it checks the download against the SHA-256 that GitHub reports. The repository is private: put a token that can read it in `GH_TOKEN` (the token is never printed and is not sent on to the storage host downloads redirect to). Run it with the Python that should get sailing_pdf (a venv's python, for example).

```bash
python tools/install_wheel.py                          # newest release: download and install the one matching wheel
python tools/install_wheel.py --version 0.3.4 --download-only --dest wheels-cache
python tools/install_wheel.py --source wheels-cache    # offline: pick the matching wheel from a folder
python tools/install_wheel.py --show                   # print what this Python needs (version, OS, CPU)
```

### From source

Download the repository and run `python -m pip install .` in its root.

### Engine

Current installations require `Pillow>=10.0` and `tesserocr==2.12.0`. pip installs the OCR wheel containing Tesseract and Leptonica; sailing_pdf ships Korean/English models. No separate executable installation or data download is required.

- Installations without the engine (source installs, other platforms) get `pypdfium2` (>=5.0,<6) as a dependency and use its PDFium as a fallback engine. Results are identical; only text-only extraction is slower.
- `sailing_pdf.engine_info()` (version, engine, and whether the bundled engine, the native core and the text-only parser are in use) and a result's `engine_version` name the engine in use; `SAILING_PDF_ENGINE=bundled|pypdfium2` chooses one.
- With a C compiler, installation also builds an optional native layout core (`sailing_pdf._native`); without one, identical pure-Python code runs (`SAILING_PDF_PURE_PYTHON=1` forces it).

Building the engine, its patch and wheels that bundle it: [pdfium/README.md](../pdfium/README.md).

### Python versions

CPython 3.10–3.15 run the same code and API; nothing is set up per version. Release wheels are one `cp310-abi3` wheel per platform (the C core uses the stable ABI) that installs on every version.

- At import the package picks its engine (the bundled one, else pypdfium2) and loads the C core; if the C core cannot load, the pure-Python code runs with identical results. `sailing_pdf.engine_info()` reports the outcome: `engine`, `bundled_engine`, `text_only_parsing`, `native_core`.
- The OCR runtime is chosen when OCR first runs: the pip-installed tesserocr in a helper process or, if it cannot load, an installed `tesseract` executable, with the warning `ocr_runtime_fallback`. `engine_info()` does not report it.
- `ocr_noise_words_removed` means the page's OCR rejected decorative stripes or words whose shape or overlap with masked text identified an artifact.
- Free-threaded builds (3.13t and later) neither take the abi3 wheel nor load the abi3 C core: they install from source with the pypdfium2 engine and run the pure-Python path, with the GIL off and the same results. With a compiler, a source install builds a C core for such a build; it gives the same results but turns the GIL back on when imported (RuntimeWarning).
- tesserocr 2.12.0 has no wheel for Windows ARM64, macOS 14 and earlier, glibc older than 2.27, musllinux aarch64 or free-threaded 3.13t. There pip builds tesserocr from source, which fails without the Tesseract and Leptonica development files and a compiler.
- Results are the same on all six versions (byte for byte on the documents compared on 2026-11-11, [record](python-versions-2026-11-11.md)). Differences that remain by design: a character assigned after the interpreter's Unicode version is dropped as non-printable, and OCR text depends on the Tesseract build.

`tools/check_python_versions.py` runs the same extraction on each interpreter in the C-core, pure-Python and pypdfium2 modes and compares the results byte for byte (exit status 1 on any difference):

```bash
python tools/check_python_versions.py        # py -0p on Windows, python3.10 … python3.15 elsewhere
python tools/check_python_versions.py --python venv310/Scripts/python.exe --pdf "document.pdf:1-3"
python tools/check_python_versions.py --installed --python venv/bin/python   # the installed package
```

## Export output

```python
result = sailing_pdf.extract("document.pdf", "output", workers=8)
```

```text
output/
  document.md          # reading-order text, tables, relative image links
  document.json        # pages, blocks, coordinates, table cells, diagnostics
  page-0001.png        # page previews (render_pages=False / --no-render to skip)
  image-<sha256>.jpg   # positive axis-aligned, opaque JPEGs, byte for byte
  image-<sha256>.png   # other embedded images (extract_images=False / --no-images to skip)
```

- `output` must be new or empty (missing parent directories are created); existing files are never overwritten. Each image is stored once per document.
- Besides paths, `bytes` and binary streams are accepted: `sailing_pdf.open(data)`, `sailing_pdf.open(stream=data, filetype="pdf")`, `sailing_pdf.extract(data)`.
- `document_files=False` leaves out `document.json` and `document.md`, for callers that use the returned result and need only the image files (a service, say).
- The order of blocks does not depend on `dpi`; `dpi` changes only pixel boxes and page image sizes.
- `document.json` is written page by page, so the whole JSON is never built in memory (peak memory of writing it for a 940-page document: 69 MiB to 1 MiB, byte for byte the same output). Past its limit the write stops at once and the partial file is removed. `to_json()` returns one string and needs memory for all of it.

## API

`doc.settings` and `page.number` are read-only. Open another document to change
settings; select another page with `doc[index]`. Bytes-like and stream inputs are
copied at open. Keep path inputs unchanged while a document is open, then reopen
after changing the file. See [cache boundary and lifetime checks](web-real-cache-identity-2026-11-02.md).

| API | Behaviour |
| --- | --- |
| `open(source, *, password="", settings=None)` | `Document` from a path, bytes or stream; use `with`. Editing: see below |
| `doc.metadata`, `doc.get_toc()`, `doc.name` | document info, bookmarks, path (empty for in-memory input) |
| `page.get_text("text" / "markdown" / "dict" / "blocks" / "words")` | reading-order text and structure, without table duplicates |
| `page.get_text("raw")` | text in the PDF's content order, without reading-order analysis (the terms of PyMuPDF `get_text()`) |
| `page.find_tables(strict=False)` | `TableList` (a tuple of `Table` plus `warnings`): `rows` / `cells` / `content` / `markdown` / `bbox`. Empty without warnings means the page has no tables; with `strict=True` a page where some were not extracted raises `ValueError` with the first warning |
| `page.get_pixmap(dpi=96)` | `Pixmap`: `save()` / `tobytes(output)` / `to_pil()` / `close()` |
| `page.extract(dpi=96)` | `PageResult` |
| `extract(source, output_dir=None, *, dpi=96, workers=1, tables=True, ...)` | `DocumentResult`: `text` / `markdown` / `pages` / `to_dict()` / `to_json()` |
| `analyze_pdf(source, settings=None, password="")` | text layout only (`LayoutResult`) |
| `extract_text(source, *, password="", settings=None)` | list of each page's `get_text("raw")`; the fastest text path, no column, table or OCR handling |

Methods called on one `Page` object share their glyph, line and table work. The development version's `words` reuses the final prose and cell ownership, so its first call may include table detection. Later `text`, `find_tables()` and `markdown` calls reuse that result. Use `analyze_pdf()` or `extract(..., tables=False)` for native prose without table detection.

The development version's `analyze_pdf()` and `analyze_page()` also check covered native glyphs and apply final regional reading order. `analyze_pdf()` and extraction without tables reload vector geometry only for sparse text, overpaint or repeated-panel candidates; ordinary prose retains text-only parsing. Native analysis never runs OCR, regardless of `Settings.ocr`; use `extract()` for scans and OCR-based mapping repair. The [706-page original-document audit](web-real-native-reading-2026-10-29.md) records the scope and limitations.

A table's `rows` remain a rectangular grid, with merged text in its first position; spans are in `Table.cells` and JSON `blocks[].cells`. The development version omits covered positions from plain text and uses HTML `table` with `rowspan`/`colspan` in Markdown when ownership is unambiguous. Genuine empty cells remain. Ambiguous overlapping spans retain the rectangular output.

```python
for table in page.find_tables():
    for cell in table.cells:
        print(cell.row, cell.column, cell.row_span, cell.column_span, cell.text)
```

### Editing, merging and annotations

Edits change only the open in-memory copy; the input file never changes. Write the
result with `doc.save(path)` or `doc.tobytes()`. Positions are **visible-page top-left
points**, as in extraction, also on rotated pages, so `block.rect`, `TableCell.bbox` and
`get_text("words")` boxes go in as they are. Colors are `(r, g, b)` in 0..1.

| API | Behavior |
| --- | --- |
| `doc.insert_pdf(source, *, from_page=0, to_page=-1, start_at=-1, password="")` | Copy pages of another PDF (path, bytes, stream or `Document`) before `start_at`; `from_page > to_page` copies in reverse |
| `doc.new_page(pno=-1, *, width=595, height=842)` | Insert an empty page and return its `Page` |
| `doc.delete_page(pno=-1)`, `doc.delete_pages(pages)` | Delete pages; at least one page must remain |
| `doc.move_page(pno, to=-1)` | Move `pno` before `to` (`-1`: to the end), as in PyMuPDF |
| `page.set_rotation(0/90/180/270)` | Set `/Rotate` |
| `page.add_highlight_annot(rects)`, `add_underline_annot`, `add_strikeout_annot`, `add_squiggly_annot` | Text markup over one box or several (the word boxes of a phrase); `content=` is the comment |
| `page.add_rect_annot(rect)`, `add_circle_annot(rect)` | Rectangle or ellipse; `fill=` interior color, `width=` line width |
| `page.add_ink_annot([[(x, y), ...], ...])` | Freehand strokes |
| `page.add_text_annot(point, text)` | Sticky note |
| `page.annots()`, `page.delete_annot(index)` | List (`Annotation`: `index`, `type`, `rect`, `content`) and remove annotations |
| `page.insert_text(point, text, *, fontsize=11, fontfile=None, color=(0, 0, 0))` | Text whose first baseline starts at `point`; `\n` breaks lines |
| `page.insert_image(rect, *, filename=None, stream=None)` | Image stretched over `rect`; JPEG data is not re-encoded |
| `page.search_for(text, *, match_case=False, whole_word=False)` | One visible-page `Box` for each matched line |
| `page.replace_text(old, new, *, count=None, match_case=True, whole_word=False, area=None, fit="squeeze", align="start", fontfile=None)` | Replace matches on this page and return a list of `Replacement` values |
| `page.delete_text(target, *, match_case=True, whole_word=False)` | Erase matching text or glyphs inside a `Box` and return the number of characters removed |
| `doc.replace_text(old, new, *, pages=None, **options)` | Edit all pages or select pages by zero-based index or by a list of indexes. The result is keyed by changed page index |
| `doc.save(path, *, overwrite=False)`, `doc.tobytes()` | Write the current state. An existing file is replaced (atomically) only with `overwrite=True`, and never the open input file itself (`cannot_overwrite_open_source`) |

- Annotations are saved with appearance streams generated by PDFium, so viewers that do not build appearances themselves show them too.
- Existing-text editing requires a bundled engine with `engine_info()["text_editing"]` set. It removes the original glyphs from page content and preserves the positions of following text. `count` applies per page, and `area` must enclose the whole match.
- `fit="squeeze"` reduces horizontal scale by up to 25% when needed. `fit="error"` rejects wide replacements, and `fit="overflow"` keeps their full width. Set `align` to `start`, `center` or `end`.
- `Replacement` carries `rect`, `old`, `new`, `font`, `fallback`, `scale` and `visible`. Supply `fontfile` for glyphs missing from embedded font subsets. The supplied font is embedded whole.
- Form XObjects, `/ActualText`, vertical writing and multiline matches cannot be edited. Use a dedicated redaction tool for sensitive data, which may also remain in metadata, bookmarks, annotations and the structure tree.
- `insert_text` writes Latin-1 text in the standard Helvetica. Other scripts need `fontfile=`, a TrueType/OpenType file embedded whole (Malgun Gothic adds about 7.6 MB); without it the call fails with `fontfile_required_for_text`.
- After an edit, the same `Page` object recomputes its extraction. After pages are added, deleted or moved, earlier `Page` objects raise `page_reference_stale`; fetch them again with `doc[i]`. `extract(workers=...)` and annotation flattening for extraction use the edited state.
- Merged pages can keep referring to objects of their source, so `insert_pdf` keeps an in-memory copy of each source until the document closes. A source given as a path is not kept locked.
- Redaction (permanent removal), form filling, encrypted saving and metadata or bookmark editing are not supported yet.

### PyMuPDF mapping

| PyMuPDF | sailing_pdf | Notes |
| --- | --- | --- |
| [`page.add_redact_annot(text=...)` and `page.apply_redactions()`](https://pymupdf.readthedocs.io/en/latest/page.html#redactions) | `page.replace_text`, `page.delete_text` | PyMuPDF applies redaction annotations. sailing_pdf edits text-showing operators. |
| `fitz.open(path)` / `fitz.open(stream=data, filetype="pdf")` | `sailing_pdf.open(path)` / `sailing_pdf.open(stream=data, filetype="pdf")` | no empty new document (`fitz.open()`) |
| `len(doc)`, `doc.page_count`, `doc[i]`, `doc.load_page(i)` | same | negative indices |
| `doc.metadata`, `doc.get_toc()` | same | same key names (no `format`/`encryption`/`trapped`); TOC as `[level, title, page]` |
| `page.get_text()` | same | **sorted into reading order**; table areas as table text |
| unsorted `page.get_text()` | `page.get_text("raw")`, or `extract_text(path)` for a whole document | the PDF's content order |
| `page.get_text("blocks")`, `page.get_text("words")` | same tuple layout | points from the visible page's top-left |
| `page.get_text("dict")` | `page.get_text("dict")` | **different schema** (`PageResult`) |
| `page.find_tables().tables[i].extract()` | `page.find_tables()[i].rows` | plus `Table.cells` (merged cells), `Table.markdown`, `Table.bbox` |
| `page.get_pixmap(dpi=...)`, `pix.save()`, `pix.tobytes("png")` | same | `save()` never overwrites |
| `page.rect`, `page.rotation` | same | `rect` is `Box(x0, y0, x1, y1)` |
| scan OCR | built-in Korean/English local OCR | [OCR/THR/isolation guide](ocr-and-isolation.md) |
| `doc.insert_pdf`, `new_page`, `delete_page(s)`, `move_page`, `page.set_rotation` | same | `insert_pdf` takes keyword arguments |
| `page.add_highlight_annot` and other `add_*_annot`, `page.annots()`, `page.delete_annot` | similar | returns the annotation index; `annots()` lists `Annotation` |
| `page.insert_text`, `page.insert_image`, `doc.save`, `doc.tobytes` | similar | non-Latin text needs `fontfile=`; `save` does not overwrite by default |
| redaction, form filling, signatures, encrypted saving, other formats | not supported | |

### Coordinates and numbering

- `Page.number` is zero-based; `PageResult.number` is one-based.
- JSON `schema_version` is `1` (0.3.4 adds `cells` to table blocks).
- `blocks[].bbox` `{x, y, w, h}` are **pixels at the chosen DPI from the visible page's top-left**.
- `blocks[].rect`, `page.rect`, `Table.bbox`, `TableCell.bbox`, `get_text("words"/"blocks")`, `LayoutResult` and `diagnostics.split_x` are **points from the visible page's top-left** (`pixel = point × dpi / 72`).
- CropBox, `/Rotate` and Form XObject transforms are applied.

## CLI

```bash
sailing-pdf document.pdf                         # Markdown on stdout
sailing-pdf document.pdf --format text           # plain text
sailing-pdf document.pdf --format json           # structured JSON
sailing-pdf document.pdf -o output --dpi 144     # Markdown + JSON + PNG/images
sailing-pdf big.pdf -o output --workers 8        # several processes
sailing-pdf big.pdf --format text --no-tables --workers 8   # fastest plain text
sailing-pdf protected.pdf --ask-password
sailing-pdf upload.pdf --timeout 30 --memory-mb 1024   # isolated tree: 30 s and 1 GiB for the whole document
```

- For automation, `--password-stdin` reads one UTF-8 password line; passwords are never command-line arguments.
- `--isolated` runs the whole extraction, PDF opening included, in a disposable process tree that is killed at its deadline (defaults 60 s, 512 MiB). It contains crashes, run time and memory; it is not a filesystem or network sandbox.
- `--timeout SECONDS` (whole-document deadline) and `--memory-mb MIB` (Windows: whole tree, POSIX: each process) are enforced by that tree, so either one implies `--isolated`. Use this path when untrusted uploads need a hard time limit.
- `--worker-timeout SECONDS` is `Settings.worker_timeout` for `--workers` of 2 or more (no limit by default): counted from the workers' start, past it they are stopped and the run fails with `worker_timeout`. It does not apply to documents too small for workers and does not imply `--isolated`.
- `0` or less, `inf` and `nan` for `--timeout` / `--worker-timeout`, and `0` or less for `--memory-mb`, fail with `invalid_settings` (exit code `1`).
- Exit codes: `0` success, `1` extraction failure, `2` invalid usage.
- On failure stderr carries only `{"ok": false, "error": {"code": "..."}}`, without document text, passwords or paths. A successful export prints `{"ok": true, "pages": N}`.

## Concurrency and workers

- PDFium is not thread-safe, even across documents. sailing_pdf serializes every PDFium call with a process-wide lock, so thread pools (FastAPI and similar) cannot crash it, but threads do not add speed. For throughput use `workers=N`.
- Workers start as plain Python subprocesses, not multiprocessing, so no `if __name__ == "__main__":` guard is needed; small documents run sequentially to avoid the start-up cost.
- Direct pypdfium2 calls in the same process are outside this lock.
- With `workers` of 2 or more, `Settings(worker_timeout=seconds)` (CLI: `--worker-timeout`) bounds the worker processes (no limit by default): past it they are stopped, the files of the call are removed, including those the workers already wrote, and `TimeoutError("worker_timeout")` is raised. An interrupt (Ctrl+C) cleans up the same way. It times the worker phase only; for a whole-document limit use the isolated path.
- The workers' results together may not exceed `max_json_bytes`; past it the workers are stopped and `output_limit_exceeded` is raised. Results travel at about half their JSON size, so any result within the JSON limit passes.
- Worker results are read back as sailing_pdf result types only, so a subverted parser in a worker cannot run code in the calling process.

## Reading order

- Rows, lines and paragraphs come from per-glyph PDFium coordinates. Two columns are detected from repeated lines on both sides of a gutter. Full-width headings and rows split the page into bands, each read **left column top to bottom, right column top to bottom, then the full-width row**. Paragraphs break at vertical gaps, numbered headings and changes of type size (headings, captions, footnotes).
- Each page is classified independently; a later form or table page cannot change an earlier paper page.
- `/Rotate` pages are handled the same way when their text reads left to right on screen. The development version can restore repeated columns of upright vertical CJK glyphs: upper bands first, then right-to-left columns read downward (`native_vertical_cjk`). Short horizontal running headers and page numbers are retained. Ambiguity or a work limit preserves content order. Vertical tables, ruby and arbitrary mixed typesetting remain unsupported ([original-page checks](web-real-cjk-vertical-2026-10-30.md)). Other unsupported directions retain PDFium's content order.
- Rotated glyphs on a horizontal page (arXiv margin stamps, vertical axis titles, vertical diagram labels) stay out of horizontal lines and follow the page's text as whole paragraphs; inside a table cell they belong to that cell. Glyphs turned one by one on a level baseline, such as some producers' italics, stay in the text.
- Pages with three or more prose columns (IRS instructions, statistical reports) are `multi_column`: each band under a full-width heading is read column by column, left to right. Pages of short aligned cells (tables) keep row order.
- Filled form fields and text annotations read in place ("Applicant name: Jane Q Example"). PDFium flattens annotations in a second open copy of the file, and the flattened page is used only if every character of the original survives. The file never changes.
- Ruled tables come from PDFium vector paths; borderless tables only from short cells aligned in at least three rows and three columns. On pages with ruled cells, borderless tables are looked for in the bands above, below and between them, and a candidate that a vertical rule runs through (the boxes of a diagram) or whose grid is less than 40% filled (scattered labels, prose broken into short runs) is not a table. Table areas are removed from prose; tables and images are inserted without breaking column order. Slide frames and one-cell boxes are not tables.

## Diagnostics and warnings

The development version can recover horizontal comparison tables with repeated paired
vertical-rule segments when matching endpoints and short text populate at least three
columns (`native_vertical_rule_table`). Numeric-only ticks, prose and text crossing the
dividers are rejected. This is not vertical-writing table support
([original checks](web-real-open-columns-2026-10-30.md)).

The development version can retain a small kana guide after its whole body line when
its position above one Han glyph and its source slots both confirm the association
(`native_ruby_reading_order`). No guide is deleted and no brackets are synthesized.
Ambiguity or work-budget exhaustion preserves the original result. This is not HTML
ruby markup or general vertical-ruby support ([original checks](web-real-cjk-ruby-2026-10-30.md)).

`native_panels` with `native_panel_order` means repeated native borders kept each panel's heading with its body. Horizontally ruled tables additionally require repeated short-cell column alignment; ambiguous empty or merged columns remain prose. See the [real web-document audit](web-real-review-2026-10-29.md).

The development version can recheck native text objects when a glyph-width mismatch suggests a broken ligature mapping. Both resampled OCR results must agree while preserving all other letters, digits and punctuation. Corrected blocks use `source="hybrid"` and `native_mapping_refined`. At most 32 objects / 64 frames share the existing OCR deadline and pixel limit. Disable this optional recheck with `ocr="off"` or `ocr_refine=False`. See the [original-document mapping audit](web-real-native-mapping-2026-10-29.md).

An interior lowercase control-mapped slot can also be restored only with source geometry,
central painted ink and two agreeing 1-3 letter OCR results with exact surrounding text.
Ambiguous alignments are rejected, sharing the same 32-object/64-frame budget.
See the [unchanged-original control-mapping audit](web-real-control-mapping-2026-10-30.md).

`native_occluded_text_removed` indicates that a later opaque rectangle covers a native glyph and the final cropped pixels confirm no visible character strokes. This check needs no OCR. Complex nested Forms, large image/vector workloads and partial occlusion remain outside this conservative check; a failed or incomplete probe preserves the original glyphs.

Thin connected chart graphics on mostly white pages use sparse-label OCR. Repeated axes verified in the pixels keep each plot's tick labels together in row order. Ambiguous letter-to-digit legend repairs require repeated code shapes and two agreeing crop readings with a confidence gain; existing digits stay unchanged. They share the region retry's deadline, 64-frame cap and pixel budget. The [real-chart audit](web-real-chart-2026-10-29.md) also records failed vertical labels.

When chart or label ink makes the crop uncertain, the source text object's active state is temporarily changed in memory. A candidate is excluded only if its crop is unchanged while inactive and the restored render exactly matches the initial render. Uniform and differential probes share 64 renders, one million pixels and a two-second page budget. They use no OCR and never save the PDF; unavailable APIs retain uncertain glyphs. See the [original-document pixel and failure-restoration audit](web-real-differential-2026-10-29.md).

Diagnostic `kind`: `two_column`, `single_column`, `blank`, `multi_column`, `regional`, `native_panels`, `rotated_text`, `ocr`, `hybrid_ocr`, `unsupported_layout`, `unsupported_rotation`, `unsupported_text_direction`, `unsupported_xfa`, `unreadable`. `native_panels` with `native_panel_order` groups headings with their bodies inside repeated vector panels. `rotated_text` restores uniformly turned native prose without OCR, using glyph angles and advance directions. Coordinates remain in the original visible page.

Full XFA forms return `unsupported_xfa` and `xfa_dynamic_content_not_extracted`.
Text, page counts and images may describe only a static fallback, not the dynamic form.
The XML/script form layout is not executed; even `ocr='force'` skips re-reading that fallback.
Visible static text is retained, and `find_tables(strict=True)` raises the warning.
XFAF forms with static PDF pages remain extractable; dynamic calculations and field semantics are not verified.
Inspect JSON `diagnostics` for completion: plain text output alone does not convey warnings.

Image export shares a per-page budget of 100,000 objects and 15 traversal levels, including filtered-out text, paths and Forms. Exhaustion stops the remaining image traversal on that page with `image_object_limit_exceeded`; previously extracted text and images remain available.

Upright non-JPEG images with unchanged aspect ratio render at exact source dimensions to avoid floating-point upscaling and resampling. Masks and clipping still apply. [Original-image pixel verification](web-real-original-image-pixels-2026-10-30.md).

Ligatures already expanded into correct Unicode characters, such as `ff` and `fi`, are preserved without OCR. Native ownership and origins distinguish shared glyph pieces from duplicate paint; unknown shared combinations survive with an overlap warning. [Native ligature verification](web-real-native-text-clusters-2026-10-31.md).

Warnings: `no_text_layer`, `low_column_confidence`, `more_than_two_columns`, `text_orientation_corrected`, `rotation_not_supported`, `text_direction_not_supported`, `rotated_tables_not_extracted`, `text_direction_tables_not_extracted`, `partially_clipped_table_not_extracted`, `table_detection_failed`, `vector_graphics_too_complex_for_tables`, `text_too_complex_for_tables`, `table_only_page`, `page_load_failed`, `page_not_rendered`, `image_skipped_pixel_limit`, `image_object_limit_exceeded`, `image_extraction_failed`.

Parent-Form and page transforms use exact pixel permutations for axis rotations/reflections and bounded inverse resampling for general angles, skew or unequal scale. Transformed JPEGs export as PNG. Final-size budgets are checked before decoding; oversized output is skipped with `image_skipped_pixel_limit`, and singular/unrepresentable transforms with `image_external_transform_not_applied`. [Verification scope](web-real-image-affine-2026-10-31.md).

Original JPEG bytes are retained only for confirmed DeviceRGB/DeviceGray. Complex or unreadable color spaces, including CMYK and ICC, retain the existing PDF-rendered colors in PNG. Special Decode/EXIF and all-profile color agreement are not guaranteed. [Actual color verification](web-real-jpeg-color-2026-10-31.md).

## Limitations and limits

- `text_scale_normalized` identifies internal layout normalization for unusually small or large type. Public text, word and table-cell coordinates stay on the original visible page. Native tables with a uniform quarter turn can also be recovered without OCR when glyph-baseline evidence supports the direction.
- Damaged files PDFium cannot open fail with `pdf_open_failed`: 8 of the 678 files in the pdf.js regression corpus. PyMuPDF recovers content from one of them (Brotli-compressed streams, a new PDF 2.0 filter).
- Built-in Korean/English OCR and THR handle scans without a usable text layer, including mixed native/scan pages. pip includes the runtime and language data; recognition never downloads models ([configuration](ocr-and-isolation.md)).
- Regional column changes, overlapping OCR boxes, panels and number fragments are handled; ambiguous free-form layouts and poor scans still require review.
- The first row of a regular rectangular table becomes the Markdown header. Merged HTML tables do not invent a header row. A really empty cell is a cell with text ""; a position no cell covers (the free corner of an L-shaped table) has no cell. Cells overlap where the drawn rules do. Tables cut by the CropBox are skipped with a warning.
- JPEGs render within pixel budgets to check alpha. A positive axis-aligned object matrix and opaque output keep the original JPEG bytes. Rotation, reflection, skew or transparency from masks/clipping retain the rendered PNG instead. JPEGs also obey `max_image_pixels` and the total-pixel check before decoding. This adds work compared with the former undecoded copy. [Real mask verification](web-real-jpeg-masks-2026-10-31.md), [original orientation verification](web-real-jpeg-orientation-2026-10-31.md).

### Default limits

| Item | Default |
| --- | --- |
| PDF size · pages | 1 GiB · 10,000 pages |
| Characters per page | 400,000 |
| Page PNG · decoded image | 40 million pixels each |
| Export total | 10 billion pixels · 100,000 images |
| Text + Markdown total | 64 million characters |
| JSON | 256 MiB |
| DPI | 36–300 |

- Exceeding a document-wide limit fails instead of truncating. A problem with one page or one image (it cannot be loaded, exceeds the render or decode budget, or has no renderable area) skips only that item, with a page warning.
- Table detection limits each page to 100,000 traversed page/Form objects, nesting depth 15, 250,000 path segments, 100,000 rule crossings and 4 million steps per stage (crossing tests, cell search, glyph assignment). Text, images, empty Forms and null handles count toward the shared object budget, reserved before fetching children. Exceeding a limit or a negative object count discards partial rules and emits `vector_graphics_too_complex_for_tables` (`text_too_complex_for_tables` for borderless tables); text remains in the prose. Headroom observed on selected originals is not a guarantee for all PDFs.

```python
settings = sailing_pdf.Settings(max_pages=100, max_pdf_bytes=50 * 1024 * 1024)
result = sailing_pdf.extract("document.pdf", settings=settings)
```

Use `extract(..., isolated=True)` / `extract_isolated()` (CLI: `--isolated`, `--timeout`, `--memory-mb`) for untrusted PDFs. Even opening happens in the child, with a default 60 s deadline, 512 MiB budget and process-tree cleanup. This path's `isolation_timeout` is the only whole-document time limit; `worker_timeout` covers the worker phase only. This is not an OS permission sandbox ([details](ocr-and-isolation.md)).

## Development

```bash
python -m pip install -e ".[test]"
python setup.py build_ext --inplace   # optional: native core (and the engine binary, when present)
python -m pytest
SAILING_PDF_ENGINE=pypdfium2 python -m pytest   # the fallback engine
python benchmarks/reading_order.py
python benchmarks/tables.py                  # table detection, structure and cells (--labels folder: your own)
python benchmarks/conservation.py your.pdf   # no lost or repeated text
python tools/vendor_pdfium.py   # regenerate the engine bindings (from pypdfium2 5.14.0)
```

- Existing synthetic regression tests are supplemented by `tests/test_web_real.py`, which verifies SHA-256 hashes and reads unmodified PDFs from official publishers. Run `python benchmarks/web_corpus.py --download` to prepare the cache; these tests skip if sources are absent. New real-document accuracy and performance audits do not generate PDF inputs. Korean regression tests use Malgun Gothic on Windows; elsewhere set `SAILING_PDF_TEST_FONT`.
- `tests/test_native.py` checks that the native core and pure Python give identical results.
- Run tests locally using the commands above. GitHub Actions runs manually only, with no push, PR or scheduled triggers. Start `release.yml` when platform engines/wheels are needed; manually selecting a `v*` tag attaches them to a release.

## License

**sailing_pdf's own code is released under the Apache License 2.0** (Copyright 2026 Aminoragit). See [LICENSE](../LICENSE), provenance in [NOTICE](../NOTICE) and third-party components in [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md). This is not legal advice; check the duties for your form of redistribution.

**The license of project-owned code may change in future releases.** Any change will be stated for that release and does not retroactively revoke rights granted for versions already released under Apache-2.0. It is limited to code the copyright holders have the right to relicense. Contributions and third-party dependencies keep their own rights and licenses.

| Component | Role | License |
| --- | --- | --- |
| sailing_pdf (including internal paper_columnfix and tables) | API, layout, table detection | Apache-2.0 |
| sailing engine: [PDFium](https://pdfium.googlesource.com/pdfium/) + [text-extraction patch](../pdfium/README.md) | bundled PDF engine (`sailing_pdf/_pdfium`, release wheels) | BSD-3-Clause plus the third-party terms of its build (`sailing_pdf/_pdfium/licenses/pdfium`) |
| engine bindings and helpers (taken from [pypdfium2](https://github.com/pypdfium2-team/pypdfium2), package names changed) | `sailing_pdf/_pdfium` | Apache-2.0 OR BSD-3-Clause (`sailing_pdf/_pdfium/licenses/pypdfium2`) |
| [pypdfium2](https://github.com/pypdfium2-team/pypdfium2) | fallback engine where none is bundled | Apache-2.0 OR BSD-3-Clause |
| [Pillow](https://github.com/python-pillow/Pillow) | image buffers and encoding | MIT-CMU (HPND family) |

Table detection re-implements the method documented by pdfplumber (MIT) on PDFium; pdfplumber is not a dependency (notice in THIRD_PARTY_NOTICES.md). When redistributing binaries, wheels, executables or containers, keep LICENSE/NOTICE and the engine notices in `sailing_pdf/_pdfium/licenses`. [pypdfium2 licensing](https://github.com/pypdfium2-team/pypdfium2#licensing)
