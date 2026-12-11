# Linux bundled-engine wheel validation

Both Linux `0.5.0` release-format wheels built from commit `7631122` passed
the selected installed-package checks. The x86_64 wheel passed on CPython
3.10–3.15; the aarch64 wheel passed on CPython 3.12 under QEMU. Both include
the pdfnora PDFium engine and the compiled `abi3` C core. These are local
validation artifacts, not newly published GitHub or PyPI releases.

Machine-readable hashes, build inputs and individual runtime results are in
[the evidence record](linux-bundled-wheel-validation-2026-11-12.json). The
reusable installed-package probe is
[`tools/check_linux_bundled_wheel.py`](../tools/check_linux_bundled_wheel.py).
No runtime source changes were needed for these checks.
The 143-task tracker marks PKG-02 complete for the selected installation
matrix; broader platform and accuracy requirements remain separate.

## Artifacts and provenance

The wheels and `SHA256SUMS.txt` are in
`dist/linux-bundled-validation-2026-11-12/`.

| Architecture | Wheel | SHA-256 |
|---|---|---|
| x86_64 | `0.5.0 release-format wheel (cp310-abi3-manylinux2014_x86_64.manylinux_2_17_x86_64.manylinux_2_28_x86_64)` | `16fa08704db6bd07aabcc676399c7d1acfe8f93003864c37f23b8b34101894cc` |
| aarch64 | `0.5.0 release-format wheel (cp310-abi3-manylinux2014_aarch64.manylinux_2_17_aarch64.manylinux_2_28_aarch64)` | `32c20cd079fc1b1e8cea6ee39ea41adaed34f7a2841a5741545dc65e465a0db5` |

The engines came from the actual
[archived evidence for the v0.3.4 release](https://github.com/Aminoragit/PDFnora/blob/e58c4ffdd4f0925ea8048ed9a8e4a4da3d178748/docs/linux-bundled-wheel-validation-2026-11-12.json).
Downloaded engine archives and old release wheels matched the SHA-256 digests
returned by GitHub. Each old wheel's engine binary also matched its engine
archive. Import and engine/C-core availability were checked in clean x64 and
ARM64 environments for those old wheels; the functional results below apply
to the newly built `0.5.0` wheels.

Reusing these engines follows `release.yml`: both `key.txt` values match the
current engine inputs, including PDFium `chromium/8076`, pdfium-binaries commit
`5b4d6b2ede1c1b0e17f5dc7b996c42d68d534ca8`, and the aggregate patch/script hash
`b2f868c5f897b2060fa84351dee81882d19ebcdc360e9e77d875308700db7dcf`.
The patch and `package-engine.sh` are byte-identical between v0.3.4 and the
tested source revision. PDFium itself was not recompiled.

The source archive was made with `git archive` at `7631122`. Each wheel used
the release `prepare-wheel.sh`, pypdfium2 `5.14.0` platform bindings, CPython
3.10.22, GCC 14.2.1, and `auditwheel repair --plat manylinux_2_28_<arch>` inside
the official architecture-specific manylinux image. The exact image digests
are recorded. These latest image digests differ from the older images pinned
inside cibuildwheel 4.3.1; this was a local release-format build, not execution
of the entire GitHub workflow.

The C core used `Py_LIMITED_API=0x030A0000`, `-O3`, `-ffp-contract=off` and
`-fno-fast-math`. Wheel modules match the build archive byte for byte and the
pinned Git revision after LF normalization. This Windows `git archive`
applies CRLF to Python/C/setup files; the record distinguishes build-input
hashes from canonical Git hashes. No source behavior differs.

## Installed-package results

| Environment | CPython | Selected checks | Result |
|---|---|---|---|
| x86_64, manylinux 2.28 | 3.10.22, 3.11.18, 3.12.16, 3.13.18, 3.14.10, 3.15.2 | Offline install, `pip check`, bundled engine and C core, text-only switch, extraction, render pixels, two real native pages, isolated API and JSON CLI | All six passed |
| x86_64, `python:3.11-slim-bookworm` | 3.11.18 | Same installed probe plus actual English and Korean OCR | Passed |
| aarch64, `python:3.12-slim`, QEMU | 3.12.16 | Same installed probe plus actual English and Korean OCR | Passed |

There were eight installed probe processes: six ABI environments and two
minimal runtime environments. Every run used a new venv, a working directory
outside the repository, `--network none` and pip `--no-index --only-binary`.
Only the wheel and predownloaded declared dependencies were installed.
`pypdfium2` was absent in all eight probes. The minimal runtime images had
neither a C compiler nor a system `tesseract` executable; no OS packages were
installed. The repository mount supplied read-only PDFs and the probe script,
not runtime modules, engines or models. Imports resolved inside each venv,
and `/proc/self/maps` confirmed the wheel's engine binary was loaded.

The small diverse input set was:

- A generated one-page PDF with ten text lines and a blue vector rectangle:
  text-only parsing was actually enabled, and rendering after a text-only
  load retained the expected dimensions and blue pixels. Direct extraction,
  isolated extraction and isolated JSON CLI agreed.
- Samsung Korean report p56: native text, four detected table blocks, the
  last two table titles in order, and populated cell structures.
- IRS 1040 p1: the interest/dividend rows remained in order and the W-2 margin
  instruction remained present.
- NIST Handbook p41 (`eng`) and KRIHS p7 (`kor+eng`): forced OCR with refinement
  disabled, one actual native OCR frame per page and architecture, four frames
  total. The installed `_tesseract.py` subprocess returned success, the
  expected phrases were present, and no external-runtime fallback occurred.

Raster hashes and native result/word/table payload hashes matched across
all eight environments. The x64 and ARM64 OCR input rasters and extracted text
hashes also matched. Raw TSV hashes differed between architectures, so exact
TSV identity is not claimed. Expected OCR quality warnings remain, including
low resolution and reconstructed tables; these probes do not establish
general recognition accuracy.

In a separate x64 CPython 3.12 environment, the installed bundled wheel was
compared with stock pypdfium2 `5.14.0`, both PDFium `156.0.8076.0`. The existing
`test_engine_parity.py` comparator exercised three distinct PDFs (content
streams, CJK CID fonts, and IRS 1040 p1) through eight APIs: 24 paired
comparisons, including 36-DPI exports and export after a text-only load.
Results and render hashes matched exactly after the comparator's documented
engine/timing normalization. Neither side returned a captured API error.
Only the bundled engine enabled text-only parsing. This separate environment
does not weaken the no-fallback assertion in the eight clean probes.

## Package checks and reproduction

Both wheels passed:

- `auditwheel show` and repair, resolved linked system libraries, ELF64 machine
  checks, and `abi3audit 0.0.26 --strict` with zero ABI mismatches or violations.
- Verification of every file's `RECORD` hash and length; the engine, compiled
  C core, current Python modules, `py.typed`, English/Korean models, model
  provenance, licenses and notices were present.
- Metadata checks: `cp310-abi3`, platform-specific wheel, pinned
  `tesserocr==2.12.0`, and no required pypdfium2 fallback.

Two verifier assumptions were corrected while inspecting the existing x64
artifact: ZIP directory entries are not RECORD files, and Windows archive
line endings require comparison with the actual build input plus LF-normalized
Git source. The wheel was unchanged; these were verification-script issues.

`auditwheel` additionally qualified both binaries for manylinux 2.17, explaining
the extra filename tags. The selected Pillow/tesserocr wheels require glibc
2.27 or later; an older wheel tag on pdfnora alone does not establish that
the full dependency stack works on an older distribution.

Local orchestration scripts, logs, downloaded dependencies and source archive
remain in `build/linux-bundled-validation/`. A copy of the scripts and logs is
included alongside the validation artifacts. The probe can be reused after
installing a wheel and its dependencies into a clean Linux venv:

```sh
cd /tmp
/path/to/venv/bin/python /source/tools/check_linux_bundled_wheel.py \
  --corpus /source/.venv --ocr --output /results/probe.json
```

Without `--corpus --ocr`, the generated text/render/isolation checks run without
the cached real PDFs. With `--ocr`, the probe requires the pinned real inputs
and intentionally rejects a system Tesseract executable.

## Limits

ARM64 was emulated, not tested on physical ARM hardware, and only CPython 3.12
was exercised there. Free-threaded Python, musl, glibc 2.27 runtime execution,
other operating systems, a full test suite and the full PDF corpus were not
part of this follow-up. Existing Windows OCR application-policy limits remain
as documented in the [installation report](install-validation-2026-11-12.md).
No remote release was published and no release workflow was dispatched.
