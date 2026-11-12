# C layout core: build, warnings, differential fuzzing and sanitizers (2026-11-11)

Verification record for `sailing_pdf/_native.c`, the optional C layout core, after this session's
changes. The same binary on CPython 3.10–3.15 and on free-threaded builds is covered by
[python-versions-2026-11-11.md](python-versions-2026-11-11.md); the last change to `lines()` and
`paragraph_blocks()` by [row-order-fix-2026-11-11.md](row-order-fix-2026-11-11.md).
Scratch data (not versioned): `build/native-check/`.

Summary:

- The in-place Windows x64 binary is the build of the current source: a rebuild with the setup.py
  flags differs from it only in 6 timestamp bytes.
- MSVC `/W3`, the setuptools default, gives 0 warnings with CPython 3.10–3.15 headers (before: 2
  C4005 with 3.10–3.13 headers). gcc's default level gives 0 (before: 2).
- New seeded differential fuzzing compares every geometry and text function of the C core with the
  pure-Python reference. It found four mismatches, all fixed.
- Under ASan and UBSan (gcc 14.2, Linux x64) the current source, row-order change included,
  passes the native tests with no report; the original source halts.

## 1. Source and binary

State at 2026-11-11 15:20; any later change to `_native.c` makes this section stale.

| item | value |
|---|---|
| source | `sailing_pdf/_native.c`, 90,468 bytes, SHA-256 `f5c57baaa79bb1b7ced620ac30cda495a29ca31b1f04238f5981a11eb1a5aec3` (the working copy, mixed CRLF and LF line endings; with LF only `ce0dbbd455cff5c7a0477aa7ce381a17732c5f6442eb62fb38a19aa3104472f7`). HEAD `3983b65` plus the fixes in section 4 and the row-order change. |
| in-place binary | `sailing_pdf/_native.pyd`, 51,712 bytes, SHA-256 `16901300348e123962dad92017071b4cbf33950c9e0c76c3418d4d4fa7df8da4`. Imports `python3.dll` (stable ABI), `KERNEL32.dll`, `VCRUNTIME140.dll`, `api-ms-win-crt-math-l1-1-0.dll` and `api-ms-win-crt-runtime-l1-1-0.dll`; exports only `PyInit__native`. |
| correspondence | Building that source with the flags below (`build/native-check/build_pyd.py 3.15`) gave `6704a85f4384252e795473e603a203d54b590bc77652b2f0bf45d8ee15f596c1`, 51,712 bytes. The two files differ in 6 bytes, all timestamps: the COFF header TimeDateStamp (file offsets 280–282) and the TimeDateStamp of the POGO debug-directory entry (40244–40246). |
| toolchain | MSVC cl 19.51.36260 (x64), link 14.51.36260.0, CPython 3.15.0 headers |
| loaded by | CPython 3.10.11, 3.11.9, 3.12.10, 3.13.16, 3.14.10 and 3.15.0, native and pure-Python results identical on each ([python-versions](python-versions-2026-11-11.md), section 2) |

Build flags (`setup.py`, plus setuptools' defaults for MSVC):

- MSVC: compile `/O2 /W3 /GL /DNDEBUG /MD -DPy_LIMITED_API=0x030A0000 /fp:precise`, link
  `/INCREMENTAL:NO /LTCG /DLL /EXPORT:PyInit__native`.
- gcc and clang: `-ffp-contract=off -fno-fast-math` and `-DPy_LIMITED_API=0x030A0000`, after the
  interpreter's default flags.
- `/fp:precise` and `-ffp-contract=off` keep the compiler from fusing multiply-adds, so results can
  match Python bit for bit. Free-threaded interpreters have no stable ABI; there setup.py builds a
  full-API extension without `Py_LIMITED_API`.

The in-place binary does not follow the source. After any change to `_native.c`, run
`python setup.py build_ext --inplace`; until then the checkout and its tests load the old binary
(`tests/test_native_differential.py` reports a crash with "rebuild the native core from _native.c").
Every build has a new SHA-256 because the PE timestamps change, so a rebuild is compared with the
in-place binary outside those fields, as above, not by hash.

## 2. Compiler warnings

| compiler, CPython headers | level | HEAD `3983b65` | now |
|---|---|---:|---:|
| MSVC, 3.10, 3.11, 3.12, 3.13 | `/W3` (setuptools default) | 2 (C4005) | 0 |
| MSVC, 3.15 | `/W3` | 0 | 0 |
| MSVC, 3.10, 3.11, 3.12, 3.13 | `/W4` | 19 | 16 |
| MSVC, 3.15 | `/W4` | 17 | 16 |
| gcc 12.2, 3.10, 3.11, 3.12 | default | 2 | 0 |
| gcc 12.2, 3.10, 3.11, 3.12 | `-Wall -Wextra` | 18 | 16 |

- C4005 and gcc's "redefined": CPython 3.10–3.13 define `PySequence_Fast_GET_SIZE` and
  `PySequence_Fast_GET_ITEM` under the limited API, and `_native.c` defined its own function forms.
  It now `#undef`s each of its ten replacement macros before defining it.
- Remaining at `/W4`: 15 C4100 (unreferenced parameters: `self` of module functions, `unused`,
  `closure`) and 1 C4459 (`methods` hides a global). The C4459 for `box_type` is gone. Remaining
  with `-Wall -Wextra`: 15 unused-parameter and 1 missing-field-initializers (`m_slots` of
  `PyModuleDef`).
- The MSVC "now" column was measured on the current source (`f5c57baa…`, with 3.10, 3.13 and 3.15
  headers) and on the fix before the row-order change (`4db106ed…`, with 3.10–3.15 headers): the
  same counts. The gcc column was measured on `4db106ed…` only.

## 3. Differential fuzzing

`tests/test_native_differential.py` (new, 11 tests):

- Each geometry and text function the C core exports is called twice on the same generated input:
  natively, and through the pure-Python reference (`paper_columnfix._native` cleared, `_PyGlyph`
  glyphs), as `SAILING_PDF_PURE_PYTHON=1` runs. Results must be identical. Floats are compared by
  `float.hex`, so `0.0` and `-0.0` differ.
- Inputs are valid but adversarial: what PDFium and the passes after it can produce (finite
  coordinates; unique char indices where the line memo keys on them), pushed to the edges. That
  includes empty and single glyphs, identical, zero-size and inverted boxes, exact ties, negative,
  tiny and huge coordinates, baselines a hair apart, turned glyphs, mixed scripts and control
  characters, many rows and columns, and `Settings` anywhere inside their validation, unbounded ints
  included.
- `characters` and `path_rules` read PDFium pages; `tests/test_native.py` compares those on whole
  PDFs.
- Seeded: every case draws from `random.Random("<seed>:<test>:<number>")`, so a failure names the
  case that reproduces it. `SAILING_PDF_FUZZ_SEED` changes the seed (default `sailing-native`) and
  `SAILING_PDF_FUZZ_ITERATIONS=N` multiplies the cases per test.

| run | source | result |
|---|---|---|
| default (1 iteration), about 11 s | current | 11 passed on each of CPython 3.10–3.15 |
| `SAILING_PDF_FUZZ_ITERATIONS=20`, default seed | `4db106ed…` (fixes) | 11 passed in 200 s, about 22,300 cases |
| `SAILING_PDF_FUZZ_ITERATIONS=20`, seed `rowfix-final-0.5` | current | 11 passed in 217 s |

## 4. Mismatches found and fixed

| # | mismatch | reachable from | fix | test |
|---|---|---|---|---|
| 1 | `Settings` counts beyond 2**63 raised OverflowError in the core (Python compares them fine), and `min_lines * 2` was a signed overflow for counts above 2**62 | public `Settings` (`minimum_column_lines`, `minimum_line_characters`) | an `O&` converter saturates counts at `PY_SSIZE_T_MAX`, which no count or length reaches; the comparison is now `m / 2 < min_lines` | `test_settings_counts_beyond_ssize_t` |
| 2 | negative glyph indices crashed the core (it read outside the char array); an index of `PY_SSIZE_T_MAX` overflowed `index + 1` | glyphs built by callers (PDFium's char indices are non-negative) | slice bounds as in Python (negative ones count from the end), overflow-free index steps | `test_extreme_indices_match_and_stay_in_bounds` |
| 3 | `lines()` before `configure()` crashed | calling the module directly | `RuntimeError("_native.configure() was not called")` | `test_unconfigured_core_raises_instead_of_crashing` |
| 4 | the median of zero sizes could be `0.0` where Python gives `-0.0`, or the reverse | zero-size glyph boxes | a zero middle takes its sign from input order, as `sorted()` keeps it | `test_zero_size_glyphs_keep_the_sign_of_zero` |

## 5. Non-finite coordinates (recorded, not changed)

NaN and infinite coordinates are outside the core's contract. With NaN, Python's `max()`, `min()` and
sorts depend on argument order, and the core does not imitate that: `reads_left_to_right`,
`text_rows`, `lines`, `type_size`, `paragraph_blocks` and the layouts built on them can differ.
`split_upright`, `word_groups`, `column_split` and `wide_rows` still match, and nothing crashes
(`test_non_finite_coordinates`).

No such glyph reaches the layout. `_characters` (both cores) drops a char box unless the sum of its
four coordinates is finite and maps it with the finite visible matrix; the passes that create glyphs
later check `math.isfinite` themselves or scale finite glyphs by finite factors. The difference
therefore needs input that PDFium output never produces.

## 6. Sanitizers

`tools/native_sanitizer.py` (new) runs in Docker (`python:3.12-slim`: gcc 14.2.0, Python 3.12.15):

- It compiles `_native.c` with `gcc -shared -fPIC -O1 -g -fno-omit-frame-pointer
  -fsanitize=address,undefined -fno-sanitize-recover=all`, plus setup.py's `-ffp-contract=off
  -fno-fast-math` and `-DPy_LIMITED_API=0x030A0000`, into a copy of the package inside the container.
  The checkout is mounted read-only.
- It runs `tests/test_native_differential.py` and `tests/test_native.py` with the ASan runtime
  preloaded and `PYTHONMALLOC=malloc`. Leak detection is off and CPython itself is not instrumented.
  A report halts the process (exit status 86 for ASan, 87 for UBSan).
- Positive controls run first: a heap-buffer overflow and a signed overflow in a throwaway library
  must both be reported.

| source (SHA-256 of the file compiled) | result |
|---|---|
| HEAD `3983b65` (`74b45dd9…`, the HEAD blob) | halts: UBSan reports the signed overflow and ASan the NULL dereferences that fixes 1 and 2 remove |
| fixes (`4db106ed…`, the working copy at 13:12) | both controls reported; 14 tests passed in 51 s with no report |
| current (`f5c57baa…`, adds the row-order change) | both controls reported; 14 tests passed in 54 s with no report (built `_native.abi3.so` `cc6d28f8…`) |

MSVC's `/fsanitize=address` builds and runs on Windows, but is far too slow for these tests.

## 7. Not verified

- Only the in-place Windows x64 binary is recorded. Linux and macOS binaries come from the manual
  "Engine and wheels" workflow and have not been built from this source.
- Free-threaded builds: the full-API build loads but turns the GIL back on, because `_native.c` does
  not declare `Py_mod_gil` ([python-versions](python-versions-2026-11-11.md), section 8).

## 8. Reproduce

```
python setup.py build_ext --inplace        # after any change to _native.c
python -m pytest tests/test_native.py tests/test_native_differential.py -q
SAILING_PDF_FUZZ_ITERATIONS=20 SAILING_PDF_FUZZ_SEED=another-seed python -m pytest tests/test_native_differential.py -q
python tools/native_sanitizer.py           # Docker with a Linux engine; --iterations N for more cases
```
