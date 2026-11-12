# Installed package verification on Windows and Linux

Built version `0.5.0` from the current sources with `python -m build`. The
Windows wheel uses the bundled sailing PDFium and the `cp310-abi3` C core.
The source archive built a `py3-none-any` fallback wheel in the compiler-free
Linux container. The Linux fallback resolves PDFium through pypdfium2.

| Platform | CPython | PDF engine / C core | OCR runtime | Observed result |
|---|---|---|---|---|
| Windows x64 | 3.10.11, 3.11.9, 3.12.10, 3.13.16, 3.14.10, 3.15.0 | Bundled PDFium / yes | Existing Tesseract executable | Clean wheel install, import, `get_text()`, four detected tables in order, English OCR and CLI passed. |
| Windows x64, final wheel | 3.15.0 | Bundled PDFium / yes | Existing Tesseract executable | Final OCR filter, English and Korean scan probes and isolated CLI passed. |
| Linux x64, `python:3.11-slim-bookworm` | 3.11.18 | pypdfium2 5.15.2 / no | tesserocr 2.12.0 | Offline wheel install, import, table extraction, English OCR and isolated CLI passed. |
| Linux x64, `python:3.12-slim` | 3.12.15 | pypdfium2 5.15.2 / no | tesserocr 2.12.0 | Same offline checks plus Korean OCR passed. |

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
remains unavailable. An installed Linux wheel with the custom bundled PDFium
was outside this local build. Linux ARM, macOS, free-threaded Python and wheel
availability on other unsupported targets were not tested.

Local validation artifacts are under `dist/validation-2026-11-12/` and
`.venv/defects/linux-wheels/`. SHA-256 of the final archives:

| Artifact | SHA-256 |
|---|---|
| `sailing_pdf-0.5.0-cp310-abi3-win_amd64.whl` | `38dcade6b556a1f5296b59185d05e2905863e904b17a8e427117888a0c197f8b` |
| `sailing_pdf-0.5.0.tar.gz` | `869ab7ecc13d1d19b1ac47b5eae24c313a6b79649185c398fc0202733b2a4fec` |
| `sailing_pdf-0.5.0-py3-none-any.whl` | `17d6c805239fd0493c4277b9e5b8f34b0f68a45ce0b10e26075020ab5b09f0ea` |
