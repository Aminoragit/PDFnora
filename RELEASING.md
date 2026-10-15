# Releasing sailing_pdf (maintainers)

1. Publish only this folder's source, README files, packaging metadata, license notices,
   tests and benchmarks. Never commit private PDFs, extracted text or images, `.venv`,
   or benchmark outputs from private documents.
2. Fill in `[project.urls]` in `pyproject.toml` once the GitHub repository exists.
3. Bump `__version__` in `sailing_pdf/__init__.py` and add a `CHANGELOG.md` entry.
4. Confirm CI is green (tests on Linux/Windows/macOS, oldest dependencies, `twine check`).
5. Build and inspect: `python -m build`, then check the wheel and sdist contents.
   Publish platform wheels built with cibuildwheel so users get the optional native
   layout core (`sailing_pdf/_native.c`); the sdist still installs as pure Python where no
   C compiler is available. The patched PDFium in `pdfium/` is not part of the package.
6. Provenance is recorded in `NOTICE`. No formal clean-room process is claimed.
   Confirm that the copyright holders of the adapted code agree to the stated license
   before the first public release.
