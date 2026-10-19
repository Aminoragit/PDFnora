# Releasing sailing_pdf (maintainers)

1. Publish only this folder's source, README files, packaging metadata, license notices,
   tests and benchmarks. Never commit private PDFs, extracted text or images, `.venv`,
   or benchmark outputs from private documents.
2. Keep `[project.urls]` in `pyproject.toml` pointing at the repository.
3. Bump `__version__` in `sailing_pdf/__init__.py` and add a `CHANGELOG.md` entry.
4. Confirm CI is green (tests on Linux/Windows/macOS, oldest dependencies, `twine check`).
5. Build and inspect: `python -m build`, then check the wheel and sdist contents.
   Release wheels come from `.github/workflows/release.yml`: push main first (it builds
   and caches the engines and tests every wheel), then push the tag `vX.Y.Z`, which
   reuses the cached engines and attaches wheels, sdist and engine archives to a
   pre-release. Never tag a commit whose message contains `[skip ci]`: GitHub skips the
   tag's run too. If that happened, run "Engine and wheels" by hand on the tag
   (Actions, Run workflow, choose the tag). Each wheel bundles the sailing engine and the
   native layout core and requires no pypdfium2; the sdist never contains the engine and
   installs on pypdfium2 (as pure Python where no C compiler is available). For a local
   Windows x64 wheel, set `SAILING_PDF_ENGINE_BINARY` to the engine (see
   `pdfium/README.md`) and check that `sailing_pdf/_pdfium/_raw/sailing_pdfium.dll` and
   `sailing_pdf/_pdfium/licenses/` are in it.
   The repository also keeps each release's wheels in `wheels/X.Y.Z/` with
   `SHA256SUMS.txt`: take them from the release (or the tag run's `wheels-*` artifacts),
   check every hash against the release page, and commit them. `MANIFEST.in` prunes
   `wheels/`, so the sdist never contains them.
6. Provenance is recorded in `NOTICE`. No formal clean-room process is claimed.
   Confirm that the copyright holders of the adapted code agree to the stated license
   before the first public release.
