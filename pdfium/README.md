# The pdfnora engine

pdfnora ships its own PDF engine: PDFium built with
[`pdfnora-text-extraction.patch`](pdfnora-text-extraction.patch), which makes
single-process text extraction faster than PyMuPDF's `get_text()` while producing the
same results as stock PDFium. Its Python binding layer is `pdfnora/_pdfium`
(pypdfium2's bindings and helpers under a private package name, see below), and the
binary sits next to it as `pdfnora/_pdfium/_raw/pdfnora_pdfium.dll`. Where a package
carries no engine binary, pdfnora runs on an installed pypdfium2 instead, and it also
detects this patch in a pypdfium2 whose library was replaced by such a build.

## What the patch changes

1. **Text-only parsing**, a new export `FPDF_SetTextOnlyParsing(FPDF_BOOL enable)`.
   Pages loaded while it is on keep only what text extraction reads:
   - no path objects and no clip paths; path construction after `m` or `re` is
     skipped by a byte scanner, without tokens or number conversion;
   - operators that only set colors, paint shadings or set line parameters
     (`CS cs SC sc SCN scn G g RG rg K k sh w J j M d i ri`) are skipped;
   - image XObjects are parsed for their dictionaries only: their data stays in the
     file and is read if something asks for it later.

   Text, image objects, Form XObjects, marked content and the graphics state otherwise
   are parsed as usual. Type3 glyph procedures are always parsed in full, because glyph
   boxes and widths come from their paths. pdfnora turns the switch on only around
   page loads for text-only work: `analyze_pdf` and
   `extract(tables=False)` without renders or images. Pages loaded this way must not
   be rendered or searched for table rules.
   The development version reloads sparse text, overpaint and repeated-panel
   candidates with text-only parsing off before visibility renders or panel recovery.
   Ordinary prose keeps the text-only path. Native analysis never starts OCR.
   The development version's `Page.get_text("words")` shares the final block and
   table extraction pipeline, so its first call may require a full page load.
   Earlier measurements of its text-only path do not describe that behavior.
2. **Font caches**, active everywhere. CID fonts now cache glyph boxes for codes from 256
   up, and widths; CID and simple fonts cache code-to-Unicode lookups and the code of
   the space character. Each is a pure function of the code for a loaded font. Before,
   every CJK character reloaded its glyph outline through FreeType, rescanned the
   font's `/W` array and allocated a string twice.
3. **Less work per operator and text run**, active everywhere:
   - number operands are kept as written and converted only when an operator reads
     them;
   - `TJ` arrays of strings and numbers are read into a plain list instead of an
     array object per operand and an object per element (other operators still get
     the identical array object);
   - strings in content streams are no longer interned in the document's string pool,
     which grew with every text run; hex strings are decoded into a buffer sized once;
   - text pages size their character list once, count bidirectional runs directly
     instead of building a bidi string per text object, append lines without
     right-to-left characters in order without bidi segmentation, and compute the
     duplicate-glyph distance once per text object.

The patch touches 18 files (+491 and −44 lines) and applies to a clean `chromium/8076`
checkout after pdfium-binaries' patches.

## Existing-text editing

Apply [`pdfnora-text-editing.patch`](pdfnora-text-editing.patch) after the extraction
patch. It records the decoded byte span for each text-showing operator parsed in full,
and exposes the following functions in `public/fpdf_pdfnora_edit.h`:

| Export | Purpose |
| --- | --- |
| `FPDF_NoraTextEditingVersion` | Reports editing ABI version 1 |
| `FPDFTextObj_GetSourceSpan` | Stream index and byte range of `Tj`, `TJ`, `'` or `"` and its operands. Forms report index −1 |
| `FPDFTextObj_CountCodes`, `FPDFTextObj_GetCodeInfo` | Character codes, page-space bounds and advances in TJ units, excluding TJ kerning |
| `FPDFTextObj_GetCodeBytes` | Font-encoded bytes of one code |
| `FPDFPage_GetContentStream`, `FPDFPage_SetContentStream` | Read and replace one decoded stream. Writes isolate shared content before changing it |
| `FPDFFont_GetCharcode` | Unicode-to-code mapping and glyph availability |
| `FPDFTextObj_CopyEditStyle` | Queries editing restrictions and copies text spacing, clipping paths and stroke transforms to a newly created text object |

Rebuild the bundled PDFium library to pick up the current editing export.

Text-only parses and a show operator split across streams have no editable source span.
After a stream write, reload the page. PDFium compresses the rewritten data on save.
New replacement objects go into an appended stream. The generator preserves their
font encoding and stroke transform and keeps existing page resources available.

## Effect

CPU seconds on 9 real documents (9–940 pages), one process, median of 5 runs, as
multiples of PyMuPDF `get_text()`'s time:

| Measured | Stock PDFium | Patched, text-only off | Patched, text-only on |
|---|---:|---:|---:|
| PDFium page load + text page only (document in memory) | 1.14x | 0.87x | 0.40x |
| pdfnora `analyze_pdf` (native core) | 1.33x | | 0.56x (fastest runs: 0.55x) |

With the patch every one of the 9 documents is extracted at least as fast as by PyMuPDF.
On the 651-page document with 7.5 million path segments, page loading and text pages
drop from 3.02 s to 1.02 s; on the 940-page document, whose pages carry 81 MB of
images, from 1.44 s to 0.55 s.

## Verification

- 696 PDFs (9 private, 9 public, 678 from the pdf.js test corpus), 3,313 pages: identical
  `analyze_pdf` output (text, boxes, paragraphs, diagnostics) and identical `extract`
  output (text blocks and tables, and text blocks alone) with the stock and the patched
  library.
- Page renders with text-only parsing off (684 files, up to 6 pages each, 909 pages):
  identical with pypdfium2's stock library and with the patched one, so the changes
  that are active everywhere do not alter what a full page load produces.
- Image data after text-only loads: on 684 of those files, raw and decoded image bytes
  read through a document whose pages were first loaded text-only equal those of a fresh
  document. (Page renders differ on 2 pdf.js files whenever a page is loaded twice,
  with or without text-only parsing; the stock library behaves the same.)
- Text conservation (`benchmarks/conservation.py`) on 19 documents: nothing lost or
  repeated. The test suite passes with the patched library.

## Engine paths

pdfnora runs the same code on the bundled engine and on the pypdfium2 fallback.
What differs between them:

- **Text-only parsing** needs this patch: the bundled engine, or a pypdfium2 whose
  library is a patched build. There `analyze_pdf`, `extract(tables=False)` without
  renders or images, and `Page.rect` and `Page.rotation` load pages text-only; on stock
  PDFium the same loads parse the whole page. Tables, words, renders and images always
  use full page loads.
- **Diagnostics**: `pdfnora.engine_info()` reports `engine`
  (`pdfnora-pdfium 156.0.8076.0:pdfnora-text-extraction@pdfnora` or `pypdfium2 5.14.0`),
  `bundled_engine`, `text_only_parsing` and `text_editing`. `version` and `native_core` do not depend on
  the engine. `DocumentResult.engine_version` and an export's `document.json` carry the
  same engine string. `DocumentResult.engine` is `pdfium` on both.
- **Speed**: the timings under Effect describe how fast pages load, not different
  results.

`tests/test_engine_parity.py` runs these paths once per engine and requires identical
results apart from the engine string: `analyze_pdf`, `extract` with and without tables,
`Page.get_text("words")`, `Page.find_tables()`, and exports with page renders (compared
by decoded pixels) and images, also after text-only loads of the same document. With
PDFium 156.0.8076.0 it found no difference on 6 synthetic PDFs (10 pages, including
content-stream syntax that text-only parsing skips, Type3 and CID fonts) and 7 published
documents (21 pages). `RELEASING.md` describes how to run it.

## Building

Validated on Windows x64 for `chromium/8076`, the PDFium build (156.0.8076.0) bundled with
pypdfium2 5.14. The patched library must be the same PDFium build as the pypdfium2 it
serves, because pypdfium2's bindings are generated for that API.

The steps follow [pdfium-binaries](https://github.com/bblanchon/pdfium-binaries), which
builds pypdfium2's binaries:

1. Clone `depot_tools` and pdfium-binaries; put depot_tools on `PATH`; on Windows set
   `DEPOT_TOOLS_WIN_TOOLCHAIN=0`.
2. `gclient config --unmanaged https://pdfium.googlesource.com/pdfium.git --custom-var checkout_configuration=minimal`,
   add `target_os = [ 'win' ]` (or your OS) to `.gclient`, then
   `gclient sync -r origin/chromium/8076 --no-history --shallow`.
3. In `pdfium/`, apply pdfium-binaries' `shared_library.patch` and `public_headers.patch`,
   and in `pdfium/build/` its `clang_rt.patch` (plus `win/build.patch` on Windows).
4. Apply `pdfnora-text-extraction.patch` and then `pdfnora-text-editing.patch` with
   `patch -p1 --fuzz=0 -i <patch-path>`.
5. `gn gen out` with pdfium-binaries' arguments (`is_debug=false`, `pdf_is_standalone=true`,
   `pdf_use_partition_alloc=false`, `pdf_enable_v8=false`, `pdf_enable_xfa=false`,
   `is_component_build=false`, `target_cpu`, `target_os`), then `ninja -C out pdfium`.

Local Windows notes (Visual Studio Build Tools 2026, Windows SDK 10.0.26100):

- Use a short checkout path and enable long paths for git in the build shell only
  (`GIT_CONFIG_COUNT=1`, `GIT_CONFIG_KEY_0=core.longpaths`, `GIT_CONFIG_VALUE_0=true`).
- Point the build at Build Tools under `Program Files (x86)` with `vs2026_install`.
- Without SDK 10.0.28000, set `SDK_VERSION = '10.0.26100.0'` in `build/vs_toolchain.py`
  and `build/toolchain/win/setup_toolchain.py`, use `NTDDI_VERSION=NTDDI_WIN11_GE` in
  `build/config/win/BUILD.gn`, and mark `dbghelp.dll` optional in `vs_toolchain.py`
  (it is only copied for test executables).
- pdfium-binaries' `resources.rc` (version info) needs Chromium's `rc.exe`; leaving it
  out of `BUILD.gn` only drops the DLL's version resource.
- Run ninja with standard input redirected (`< NUL`) when it has no console.

## Shipping it in pdfnora

- `tools/vendor_pdfium.py` regenerates `pdfnora/_pdfium` from pypdfium2 5.14.0 (the
  release whose bindings match PDFium 156.0.8076.0): package names change to
  `pdfnora._pdfium`, the library loads as `pdfnora-pdfium`, and the license texts of
  pypdfium2, PDFium and the libraries linked into it are copied to
  `pdfnora/_pdfium/licenses`. The engine never collides with a pypdfium2 that the
  application loads itself.
- The binary is not kept in the repository. `setup.py` puts it into wheels from
  `PDFNORA_ENGINE_BINARY` (or a local build under `build/pdfium/`), and next to the
  bindings for in-place use of a checkout:

  ```bash
  PDFNORA_ENGINE_BINARY=path/to/pdfium.dll python -m build
  ```

  A wheel with the engine is platform-specific, and the bindings must be generated for
  the same platform: `tools/vendor_pdfium.py --from SITE` takes them from that platform's
  pypdfium2 wheel and records the platform in `_raw/version.json`, and `setup.py` refuses
  an engine whose bindings are for another platform. The repository keeps the Windows x64
  bindings. Without a matching engine a build depends on pypdfium2 instead.
- Manually run `.github/workflows/release.yml` to do this for every platform. It has no
  push or tag triggers. The `engine` job builds
  PDFium chromium/8076 with pdfium-binaries' steps (revision `5b4d6b2e`), applies both
  pdfnora patches after theirs with no fuzz, and packages the library under its own name
  (`.github/scripts/package-engine.sh`: `pdfnora_pdfium.dll`, `libpdfnora_pdfium.so`
  with that soname, `libpdfnora_pdfium.dylib` with that install name, ad hoc signed), with
  its licenses and `args.gn`. Engines are cached by patch and build-script hash
  (recorded in the engine's `key.txt`), so a manual tag run reuses earlier builds; once a cache has
  expired, an engine attached to an earlier release with the same key is used instead of
  a rebuild. The `wheels` job regenerates the bindings for each target
  (`.github/scripts/prepare-wheel.sh`), builds CPython 3.10–3.15 wheels with
  cibuildwheel (manylinux_2_28; the macOS deployment target follows the engine's), runs
  the test suite against each installed wheel, and checks that every wheel carries the
  engine and does not require pypdfium2. Targets: Windows x64, Linux x86_64 and aarch64,
  macOS arm64 and x86_64. Manually running on a `v*` tag attaches wheels, sdist and
  engine archives to a pre-release (`gh workflow run release.yml --ref vX.Y.Z`).
  Build logs are kept as workflow artifacts.
- At run time `pdfnora._engine` picks the bundled engine when its binary is present,
  else pypdfium2; `PDFNORA_ENGINE=bundled|pypdfium2` forces one. Check which one runs:

  ```bash
  python -c "import pdfnora._engine as e; print(e.ENGINE_VERSION)"
  ```

## Updating the engine

The engine parses untrusted files, so it should follow PDFium's branches.
Manually run `.github/workflows/engine-update.yml` when an update check is needed. If
pdfium-binaries has a newer build, it opens an issue that says whether this patch still
applies without fuzz and shows changes to PDFium's public API. It has no schedule. To update:

1. Rebase the patch: apply it to the new branch (`patch -p1 --fuzz=0`), resolve rejected
   hunks, and regenerate `pdfnora-text-extraction.patch` from the result.
2. In `.github/workflows/release.yml`, set `PDFium_BRANCH` and `PDFium_VERSION`, and
   `PDFIUM_BINARIES_SHA` to pdfium-binaries' tag for that build, whose patches match the
   branch (the macOS override for 8076 is then no longer needed).
3. Bindings come from the pypdfium2 release for the engine's build (`tools/vendor_pdfium.py`,
   `PDFIUM_BUILD`); use the matching release when there is one. Otherwise the previous
   bindings stay usable while the public API only gains functions; changed signatures or
   structs need bindings generated from the new headers.
4. Verify on a local build as above (identical output and renders, conservation, tests),
   then push main and manually run `release.yml`. The branch and patch are part of the
   engine key, so changed engines are rebuilt. A later manual tag run reuses them.

## License

PDFium is licensed under BSD-3-Clause and Apache-2.0. This patch is offered under
PDFium's BSD-3-Clause license so that it can be proposed upstream; the font caches are
general performance fixes.
