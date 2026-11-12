# Python 3.10–3.15 support check (2026-11-11)

Question: does one copy of the code and API run on every CPython from 3.10 to 3.15, detect its
environment and set itself up, and give the same results on each version?
Machine: Windows 11 x64, 16 CPUs, PowerShell. Package: `sailing_pdf` 0.5.0 from this checkout.
Checker: `tools/check_python_versions.py` (new). Scratch data (not versioned): `build/pyenvs/`.

Summary:

- **Yes, after one fix.** On 3.10, 3.11, 3.12, 3.13, 3.14 and 3.15 the same `_native.pyd`
  (cp310 stable ABI) loads, the bundled engine and its text-only parser are detected, and the
  pure-Python and pypdfium2 fallbacks switch on through their environment variables. 368 tests in
  16 modules pass on every version (2–4 skips, all caused by this machine). Extraction results
  are byte-identical across versions.
- **Fixed:** Python 3.12 changed how built-in `sum()` adds floats. Before the fix, table-rule
  coordinates on 3.10/3.11 differed from 3.12+ in the last bit, so `irs-1040-2025` p1 and
  `dino-iccv2021` p2 did not match. The fix is `paper_columnfix.plain_sum` at 10 call sites
  (section 4).
- **Inherent:** each Python version ships a different Unicode database (13.0 to 17.0). A
  character assigned after the interpreter's Unicode version is dropped as non-printable
  (section 5.1). OCR text also depends on which Tesseract build runs (section 5.2).
- **Limits of this machine:** a Windows code-integrity policy blocks tesserocr's extension
  module on 3.10/3.12/3.13/3.14 and blocks freshly pip-installed copies of the C core. In both
  cases the library fell back on its own, to the external Tesseract or to the pure-Python core.

## 1. Interpreters and dependencies

| | Source | Unicode DB | Pillow | tesserocr 2.12.0 loads |
|---|---|---|---|---|
| 3.10.11 | `py -3.10` | 13.0.0 | 12.3.0 (Pillow 13 requires ≥3.11) | no, blocked by policy |
| 3.11.9 | `py -3.11` | 14.0.0 | 13.0.0 | yes (Tesseract 5.5.3) |
| 3.12.10 | `py -3.12` | 15.0.0 | 13.0.0 | no, blocked |
| 3.13.16 | `py -3.13` | 15.1.0 | 13.0.0 | no, blocked |
| 3.14.10 | NuGet `python` 3.14.10 in `build/py314/` (SHA-512 matches the NuGet catalog) | 16.0.0 | 13.0.0 | no, blocked |
| 3.15.0 | `py -3.15` | 17.0.0 | 13.0.0 | yes (Tesseract 5.5.3) |

Each version has its own venv, `build/pyenvs/py3XX`, with these packages from PyPI wheels:
tesserocr 2.12.0, pypdfium2 5.14.0, pytest 9.2.0, reportlab 5.1.0, pypdf 7.0.1, psutil 7.2.2.
`--only-binary=:all:` resolved on all six. tesserocr's bundled DLLs are byte-identical across
versions; the policy blocks only the per-version `tesserocr.cp3XX-win_amd64.pyd`.
OCR fallback: Tesseract 5.4.0 at `C:\Program Files\Tesseract-OCR`.

## 2. Results per version

| | 3.10 | 3.11 | 3.12 | 3.13 | 3.14 | 3.15 |
|---|---|---|---|---|---|---|
| Compile 202 `.py` files (sailing_pdf/, tests/, tools/, benchmarks/) | 0 errors, 0 warnings | same | same | same | same | same |
| `engine_info()` default: bundled engine, `native_core`, `text_only_parsing` | True, True, True | same | same | same | same | same |
| `SAILING_PDF_PURE_PYTHON=1` → `native_core` | False | False | False | False | False | False |
| `SAILING_PDF_ENGINE=pypdfium2` → engine, `text_only_parsing` | pypdfium2 5.14.0, False | same | same | same | same | same |
| Native module loaded | `_native.pyd` sha256 `16901300…` | same file | same | same | same | same |
| Test subset, 368 tests (passed/failed/skipped) | 364/0/4 | 366/0/2 | 364/0/4 | 364/0/4 | 364/0/4 | 366/0/2 |
| Cross-version extraction, 7 documents × 3 modes (section 3) | identical | identical | identical | identical | identical | identical |

The 2 skips on every version are in `test_ocr.py`: Korean OCR needs `SAILING_PDF_TEST_TESSDATA`
and a Korean font. The other 2 skips on 3.10 and 3.12–3.14 are in `test_ocr_runtime.py`: the host
application-control policy blocks the OCR dependency DLL.

| Module (passed/failed/skipped) | 3.10 | 3.11 | 3.12 | 3.13 | 3.14 | 3.15 |
|---|---|---|---|---|---|---|
| test_cli | 31/0/0 | 31/0/0 | 31/0/0 | 31/0/0 | 31/0/0 | 31/0/0 |
| test_document_lifetime | 3/0/0 | 3/0/0 | 3/0/0 | 3/0/0 | 3/0/0 | 3/0/0 |
| test_engine | 5/0/0 | 5/0/0 | 5/0/0 | 5/0/0 | 5/0/0 | 5/0/0 |
| test_engine_parity | 105/0/0 | 105/0/0 | 105/0/0 | 105/0/0 | 105/0/0 | 105/0/0 |
| test_extraction | 22/0/0 | 22/0/0 | 22/0/0 | 22/0/0 | 22/0/0 | 22/0/0 |
| test_human_order | 13/0/0 | 13/0/0 | 13/0/0 | 13/0/0 | 13/0/0 | 13/0/0 |
| test_isolated | 12/0/0 | 12/0/0 | 12/0/0 | 12/0/0 | 12/0/0 | 12/0/0 |
| test_native | 3/0/0 | 3/0/0 | 3/0/0 | 3/0/0 | 3/0/0 | 3/0/0 |
| test_native_differential | 11/0/0 | 11/0/0 | 11/0/0 | 11/0/0 | 11/0/0 | 11/0/0 |
| test_ocr | 28/0/2 | 28/0/2 | 28/0/2 | 28/0/2 | 28/0/2 | 28/0/2 |
| test_ocr_runtime | 4/0/2 | 6/0/0 | 4/0/2 | 4/0/2 | 4/0/2 | 6/0/0 |
| test_parallel_resources | 30/0/0 | 30/0/0 | 30/0/0 | 30/0/0 | 30/0/0 | 30/0/0 |
| test_reading_order | 20/0/0 | 20/0/0 | 20/0/0 | 20/0/0 | 20/0/0 | 20/0/0 |
| test_robustness | 34/0/0 | 34/0/0 | 34/0/0 | 34/0/0 | 34/0/0 | 34/0/0 |
| test_row_order | 25/0/0 | 25/0/0 | 25/0/0 | 25/0/0 | 25/0/0 | 25/0/0 |
| test_tables | 18/0/0 | 18/0/0 | 18/0/0 | 18/0/0 | 18/0/0 | 18/0/0 |

Between them, these modules cover the native core and pure Python, both engines, OCR through the
tesserocr runtime and the external fallback, process isolation, multi-worker extraction, the CLI,
tables and reading order. Further checks:

- On 3.14 and 3.15 the subset was also run with `-W error::DeprecationWarning:sailing_pdf`
  (and the same for PendingDeprecationWarning and FutureWarning, plus `-W error::SyntaxWarning`).
  The results were unchanged, so no deprecated stdlib API is reached from library code.
- vermin 1.9.2 over sailing_pdf/, tests/, tools/, benchmarks/ and setup.py: the minimum version
  is 3.10. The 3.10-only constructs it found are `bisect(key=)`, `dataclass(slots=)` and
  `TemporaryDirectory(ignore_cleanup_errors=)`.
- A search of sailing_pdf/ for stdlib APIs newer than 3.10, or removed since 3.12 (`datetime.UTC`,
  `typing.Self`/`override`, `itertools.batched`, `math.sumprod`, `copy.replace`, `Path.walk`,
  `tomllib`, `ExceptionGroup`, `TaskGroup`, `StrEnum`, `warnings.deprecated`,
  `os.process_cpu_count`, `sys._is_gil_enabled`, `distutils`, `imp`, `imghdr`, ...) found none
  unguarded. Two uses are guarded: `sqlite_errorcode` is read with `getattr`
  (`_asset_budget.py:52`), and `enum.KEEP` is behind `sys.version_info >= (3, 11)`
  (`_pdfium/_helpers/document.py:672`).
- Timeouts: `_process.py` catches `concurrent.futures.TimeoutError`, which is a separate class on
  3.10 and the built-in `TimeoutError` from 3.11 on. Workers run as subprocesses, not
  multiprocessing, so the 3.14 POSIX default start method does not apply.
- Python 3.15 turns on UTF-8 mode by default (`sys.flags.utf8_mode` is 1 here; 3.10–3.14 use
  cp949 on this machine). All text I/O in the library is binary with an explicit UTF-8 (or
  UTF-16) codec, so this change has no effect.
- A numeric probe across versions: `math.fsum`, `hypot`, `sqrt`, `atan2`, trig/exp/log, `**`,
  `round`, `repr` and float formatting give the same results on all six. Built-in `sum()` of
  floats does not (section 4).

## 3. Cross-version comparison

Documents from `.venv/web-real-corpus`:

- `ircc-imm5257e.pdf` (1 page), `irs-1040-2025.pdf` (2), `jp-senate-bill.pdf` (3);
- `dino-iccv2021.pdf` pages 1–3, `kdi-outlook.pdf` pages 1–5 and 113 (OCR off);
- `tempo-paired.pdf` page 2 with `ocr="auto"`, which runs real OCR;
- a synthetic 3-page document (title, two columns, ruled table) written by the checker.

For each page the checker records `Page.extract().to_dict()`, `get_text("words")` and
`find_tables()` (tables and warnings) as canonical JSON (sorted keys, UTF-8). It compares the
JSON byte for byte in the native, pure and pypdfium2 modes. It also checks that
`extract(workers=2)` equals `workers=1` on a 32-page synthetic document.

| | Before the fix | After the fix |
|---|---|---|
| native == pure on each version | all documents | all documents |
| synthetic, ircc, jp-senate, kdi; workers=2 | identical on 3.10–3.15 | identical |
| irs-1040 p1, dino p2 | 3.10/3.11 ≠ 3.12–3.15, in all three modes | identical on 3.10–3.15 |
| tempo-paired p2 (OCR auto) | {3.10, 3.12, 3.13, 3.14} ≠ {3.11, 3.15} | unchanged: grouped by OCR runtime (5.2) |
| tempo-paired p2 with `--tesseract tesseract` (one Tesseract everywhere) | — | identical on 3.10–3.15 |

Runs with `PYTHONHASHSEED` set to 0 and to 4242 (3.10 and 3.15, native and pure) gave the same
bytes as the final run.

## 4. Incompatibility found and fixed: float `sum()` since Python 3.12

Since CPython 3.12, built-in `sum()` adds floats with Neumaier compensated summation (gh-100425).
A total of three or more floats can therefore round differently from 3.10/3.11. In
`tables.merge_edges` a rule position is the mean of its cluster,
`sum(e[0] for e in group) / len(group)`. Two observed results:

| | 3.10 / 3.11 | 3.12 – 3.15 |
|---|---|---|
| irs-1040 p1 (14 JSON values: table-cell x edges) | 422.27966715494773 | 422.2796671549479 |
| dino-iccv2021 p2 (12 JSON values: table and cell y edges) | 170.79605541736214 | 170.7960554173621 |

The fix adds `plain_sum` (`paper_columnfix.py:235`), which adds left to right. That is the
pre-3.12 `sum()`, so 3.10/3.11 output is unchanged and 3.12–3.15 now matches it. It also keeps
the old handling of infinities and overflow; `math.fsum` would raise on those. It replaces
`sum()` where the summed values are floats:

- `tables.py:221` (`merge_edges`) and `tables.py:353` (`_open_outer_edges`);
- `_native_panel_zones.py:54` and `:84`, `_native_plot_panels.py:109` (word centres);
- `_native_visibility.py:90` (matrix scale);
- `_ocr_light_text.py:46-49` (point means and covariance);
- `_ocr_refine.py:289` and `_ocr_regions.py:20` (confidence-weighted scores).

The other `sum()` calls add ints or bools, or exact half-integers (`_native_math_structure.py`),
and give the same result on every version. None of the changed sums is mirrored in `_native.c`,
and native == pure still holds on every version after the change.

```diff
+def plain_sum(values: Iterable[float]) -> float:
+    """``values[0] + values[1] + ...`` from left to right, the same on every Python version.
+
+    From Python 3.12 on, built-in ``sum()`` adds floats with Neumaier compensation, which
+    rounds some totals (coordinate means, for example) differently from 3.10 and 3.11.
+    """
+    total = 0
+    for value in values:
+        total += value
+    return total
 ...
-        position = sum(e[0] for e in group) / len(group)
+        position = plain_sum(e[0] for e in group) / len(group)
```

## 5. Differences that are inherent

### 5.1 Unicode database

The layout drops glyphs that are not `str.isprintable()` (`paper_columnfix.py:513-514`). The C core
asks the running interpreter's `str` methods on purpose, so native == pure on every version. A
code point that is unassigned in an interpreter's Unicode version counts as non-printable there.
A PDF whose ToUnicode maps glyphs to characters assigned in Unicode 14–17
(`build/pyenvs/unicode_demo.py`) extracts as follows:

| | U+1FAE0 (14.0) | U+1FAE8, U+31350 (15.0) | U+2EBF0 (15.1) | U+1FAE9 (16.0) | U+323B0 (17.0) |
|---|---|---|---|---|---|
| 3.10 | dropped | dropped | dropped | dropped | dropped |
| 3.11 | kept | dropped | dropped | dropped | dropped |
| 3.12 | kept | kept | dropped | dropped | dropped |
| 3.13 | kept | kept | kept | dropped | dropped |
| 3.14 | kept | kept | kept | kept | dropped |
| 3.15 | kept | kept | kept | kept | kept |

Between Unicode 13.0 (3.10) and 17.0 (3.15), `isprintable` changes for 15,933 code points, all of
them unassigned in 13.0. `isspace` is unchanged; `islower` changes for 253 code points, 3 of
which were already assigned. None of the compared documents contain such characters.

One way to make this version-neutral would be to keep unassigned code points (category Cn) as
visible text, in the Python layout and in `_native.c`. That would also keep garbage from broken
ToUnicode maps, which the current design drops on purpose, so it was not done.

### 5.2 OCR engine

OCR text depends on the Tesseract build. The tesserocr runtime (Tesseract 5.5.3) gives one
result; the external fallback (Tesseract 5.4.0) gives another. Each is identical across Python
versions: tesserocr on 3.11 and 3.15, the external Tesseract on all six. Pillow 12.3.0 (on 3.10)
and 13.0.0 do not change the result.

## 6. Packaging

- `py -3.10 -m pip wheel . --no-deps` was run from an out-of-tree copy (`build/pyenvs/src`) and
  produced `sailing_pdf-0.5.0-cp310-abi3-win_amd64.whl` (7.2 MB, `Root-Is-Purelib: false`).
  - The C core was compiled with `-DPy_LIMITED_API=0x030A0000` (plus setup.py's `/fp:precise`)
    and imports `python3.dll` (checked with dumpbin; the in-place `_native.pyd` does too).
  - The wheel contains `_pdfium/_raw/sailing_pdfium.dll` and the tessdata; its 81 `.py` files
    equal the checkout's.
  - Metadata: `Requires-Python: >=3.10`; `Requires-Dist: Pillow>=10.0, tesserocr==2.12.0` (no
    pypdfium2, because the engine is bundled); classifiers for 3.10 to 3.15.
- That same wheel was installed into fresh venvs of 3.12.10, 3.14.10 and 3.15.0.
  - Import, `engine_info()`, real extraction and `workers=2` all worked, with results identical
    to the checkout on 3.10.
  - The policy blocks the newly compiled `_native.pyd` ("An Application Control policy has
    blocked this file"), so these installs ran with `native_core: False`, through the automatic
    pure-Python fallback.
  - A variant wheel holding the allowed in-place binary (built from the same `_native.c`, also
    stable ABI, same tag) ran with `native_core: True` on all three versions, with the same
    results.
  - 10 repository test modules against the installed variant: 154 passed and 1 skipped
    (pypdfium2 not installed) on each version. One timing test failed on 3.12 and 3.14 while
    three sessions ran at once, and passed when re-run alone.
- pip tag selection (`pip install --dry-run --platform ...`): the cp310-abi3 wheel is accepted
  for cp310, cp312 and cp315 and rejected for free-threaded cp313t and cp314t.
- `pyproject.toml` declares `requires-python = ">=3.10"` and classifiers 3.10–3.15. `setup.py`
  builds the stable ABI unless `Py_GIL_DISABLED`. No change was needed.

## 7. Dependency matrix (what pip resolves; `pip install --dry-run --only-binary=:all:`)

| Platform | tesserocr 2.12.0 | Pillow | pypdfium2 (sdist builds only) | sailing-pdf wheel (release.yml) | `pip install sailing-pdf` |
|---|---|---|---|---|---|
| Windows x64, cp310–cp315 | wheel | 12.3.0 / 13.0.0 | wheel | cp310-abi3 | works |
| manylinux_2_28 x86_64/aarch64 | wheel (manylinux_2_27/2_28) | wheel | wheel | cp310-abi3 | works |
| macOS 15 arm64/x86_64 | wheel (macosx_15_0) | wheel | wheel | cp310-abi3 | works |
| macOS ≤ 14 | **none** | wheel | wheel | cp310-abi3 (minimum macOS taken from the engine build) | tesserocr sdist build needs Tesseract/Leptonica headers and a compiler; otherwise fails |
| glibc < 2.27 (manylinux2014 era) | **none** | 12.2.0 | wheel | none (manylinux_2_28) | sdist plus tesserocr sdist; fails without Tesseract dev files |
| musllinux x86_64 | wheel | wheel | wheel | none (`CIBW_SKIP`) | sdist with pypdfium2 engine; the C core is built if a compiler is present |
| musllinux aarch64 | **none** | wheel | wheel | none | fails like macOS ≤ 14 |
| Windows ARM64 | **none** | wheel | wheel | none | fails like macOS ≤ 14 |
| free-threaded 3.13t | **none** | 12.2.0 | wheel | abi3 not accepted | fails like macOS ≤ 14 |
| free-threaded 3.14t / 3.15t | wheel (cp314t, cp315t) | wheel | wheel | abi3 not accepted | sdist with pypdfium2 engine and a full-API C build |

Proposal, not applied (the dependencies stay as they are): give tesserocr a marker so that
sailing-pdf installs where no tesserocr wheel exists, and let OCR use the external Tesseract
fallback (`_ocr_runtime.command`) there:

```
tesserocr==2.12.0; (sys_platform == "win32" and platform_machine == "AMD64")
    or (sys_platform == "linux" and platform_machine in "x86_64 aarch64")
    or (sys_platform == "darwin" and platform_release >= "24")
```

Markers cannot express musl, glibc versions or free-threading. Those cases still need the
tesserocr sdist, or an `ocr` extra. Separately, the `test` extra and `CIBW_TEST_REQUIRES` lack
`psutil`, which `tests/test_process_pipe_lifetime.py` and `tests/test_real_light_text.py` import.

## 8. Free-threaded CPython (checked although out of scope: 3.14.10t from NuGet `python-freethreaded`)

- The checkout's abi3 `_native.pyd` does not load, because free-threaded builds ship
  `python3t.dll` and no `python3.dll`. The import fails with an ImportError and the
  pure-Python core takes over. The GIL stays off, and results equal 3.10 on every document.
- A source build makes the full-API `_native.cp314t-win_amd64.pyd`, as `setup.py` intends. It
  loads and gives the same results as 3.10. Importing it turns the GIL back on with a
  RuntimeWarning, because `_native.c` uses single-phase init and declares no `Py_mod_gil`.
  Declaring `Py_MOD_GIL_NOT_USED` would first need an audit of the module's thread safety
  (borrowed list items, static state). Not done.

## 9. Remaining gaps

- The tesserocr runtime path ran only on 3.11 and 3.15 on this machine (policy). The external
  Tesseract path ran on all six.
- Only Windows x64 was tested here. Linux and macOS wheels are covered by cibuildwheel in
  `release.yml`, which runs the full test suite on cp310–cp315 (on aarch64, on one version only).
- On every version the 16-module subset was run, not the full suite. The earlier full run on
  3.15 (`build/verify/full-315.xml`, before the fix) had 9 failures. The same 9 fail on 3.10
  with identical digests, so they do not depend on the Python version. A full run on
  `C:\Python315` after the fix gave 1296 passed, 10 failed, 2 skipped: the same 9 plus
  `test_native_geometry.py::test_enormous_native_page_with_stretched_type_stays_bounded_and_intact[1000000000-384]`.
  That test hits its 8 s isolation timeout while other programs load the machine. Timed side by
  side, the same extraction takes 9.2–9.7 s with and without the fix, so the fix does not cause it.
- The Unicode-database and Tesseract-build differences in section 5 remain by design.

## 10. Reproduce

```
python tools/check_python_versions.py                      # py -0p / python3.1x on PATH
python tools/check_python_versions.py --python build/pyenvs/py310/Scripts/python.exe ... \
    --pdf .venv/web-real-corpus/irs-1040-2025.pdf --pdf ".venv/web-real-corpus/dino-iccv2021.pdf:1-3" \
    --pdf ".venv/web-real-corpus/kdi-outlook.pdf:1-5,113" --pdf ".venv/web-real-corpus/tempo-paired.pdf:2:auto" \
    --dump build/versions --json build/versions.json
python tools/check_python_versions.py ... --pdf ".venv/web-real-corpus/tempo-paired.pdf:2:auto" --tesseract tesseract
python tools/check_python_versions.py --installed --python <venv>/Scripts/python.exe
```
