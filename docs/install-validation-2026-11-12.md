# Installed package verification on Windows and Linux

Built version `0.5.0` from the current sources with `python -m build`. The
Windows wheel uses the bundled sailing PDFium and the `cp310-abi3` C core.
The source archive built a `py3-none-any` fallback wheel in the compiler-free
Linux container. The Linux fallback resolves PDFium through pypdfium2.
The follow-up [bundled Linux wheel validation](linux-bundled-wheel-validation-2026-11-12.md)
also built and verified current `0.5.0` release-format wheels for x86_64 and
aarch64 using the matching released sailing engines.

| Platform | CPython | PDF engine / C core | OCR runtime | Observed result |
|---|---|---|---|---|
| Windows x64 | 3.10.11, 3.11.9, 3.12.10, 3.13.16, 3.14.10, 3.15.0 | Bundled PDFium / yes | Existing Tesseract executable | Clean wheel install, import, `get_text()`, four detected tables in order, English OCR and CLI passed. |
| Windows x64, final wheel | 3.15.0 | Bundled PDFium / yes | Existing Tesseract executable | Final OCR filter, English and Korean scan probes and isolated CLI passed. |
| Linux x64, `python:3.11-slim-bookworm` | 3.11.18 | pypdfium2 5.15.2 / no | tesserocr 2.12.0 | Offline wheel install, import, table extraction, English OCR and isolated CLI passed. |
| Linux x64, `python:3.12-slim` | 3.12.15 | pypdfium2 5.15.2 / no | tesserocr 2.12.0 | Same offline checks plus Korean OCR passed. |
| Linux x64, manylinux 2.28 | 3.10.22, 3.11.18, 3.12.16, 3.13.18, 3.14.10, 3.15.2 | Bundled PDFium / yes | tesserocr 2.12.0 installed | Six offline installed probes passed extraction, tables, rendering, text-only parsing and isolated CLI. |
| Linux x64, `python:3.11-slim-bookworm`, bundled wheel | 3.11.18 | Bundled PDFium / yes | tesserocr 2.12.0 | Actual English/Korean OCR and the same installed probe passed, without a compiler, system Tesseract or pypdfium2. |
| Linux ARM64, `python:3.12-slim`, QEMU | 3.12.16 | Bundled PDFium / yes | tesserocr 2.12.0 | Offline install, native extraction/tables, rendering, text-only parsing, actual English/Korean OCR and isolated CLI passed. |

The import resolved from the new environment's `site-packages` outside the
source tree. Linux runs used Docker `--network none` with only wheel files
available to pip, and had no Tesseract executable. The OCR cases were NIST
Handbook p41 (`journals`) and KRIHS p7 (`조사 방법`). The Samsung report p56
tested native text, four table blocks and their order. The isolated CLI tested
the CERN poster with OCR off.

This Windows host's application control policy rejected the pip-installed
`tesserocr` DLL in all six fresh environments. OCR reported
`ocr_runtime_fallback` and succeeded with the Tesseract executable already
installed on the host. Windows OCR with a policy-blocked DLL and no executable
remains unavailable. The follow-up closes the Linux bundled-wheel installation
gap. Physical ARM hardware, ARM Python versions other than 3.12, macOS,
free-threaded Python and wheel availability on other unsupported targets were
not tested. The current Linux wheels passed ABI/package-integrity checks;
24 selected engine/API comparisons also matched stock PDFium exactly. See the
follow-up for hashes, inputs, commands and the distinction between locally
rebuilt release-format wheels and a published release.

Local validation artifacts are under `dist/validation-2026-11-12/` and
`.venv/defects/linux-wheels/`. SHA-256 of the final archives:

| Artifact | SHA-256 |
|---|---|
| `sailing_pdf-0.5.0-cp310-abi3-win_amd64.whl` | `38dcade6b556a1f5296b59185d05e2905863e904b17a8e427117888a0c197f8b` |
| `sailing_pdf-0.5.0.tar.gz` | `869ab7ecc13d1d19b1ac47b5eae24c313a6b79649185c398fc0202733b2a4fec` |
| `sailing_pdf-0.5.0-py3-none-any.whl` | `17d6c805239fd0493c4277b9e5b8f34b0f68a45ce0b10e26075020ab5b09f0ea` |
