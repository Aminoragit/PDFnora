# Releasing pdfnora (maintainers)

1. Publish only this folder's source, README files, packaging metadata, license notices,
   tests and benchmarks. Never commit private PDFs, extracted text or images, `.venv`,
   or benchmark outputs from private documents.
2. Keep `[project.urls]` in `pyproject.toml` pointing at the repository.
3. Bump `__version__` in `pdfnora/__init__.py` and add a `CHANGELOG.md` entry.
4. Run the checks locally. There is no automatic CI: GitHub Actions starts nothing on
   pushes, tags, pull requests or schedules (removed in 18310bc; see
   `docs/pdf-completion-contract.md`, section 8).
   - After any change to `pdfnora/_native.c`, rebuild the in-place core first
     (`python setup.py build_ext --inplace`); otherwise the tests load the old binary.
   - The tests of the changed area, for example `python -m pytest tests/test_cli.py -q`.
   - The full suite: `python -m pip install -e ".[test]"`, then `python -m pytest`.
     Tests whose real documents are not cached under `.venv` skip; fetch them with
     `python benchmarks/web_corpus.py --download`.
   - Engine parity, as described under "Engine parity" below.
   - `python tools/check_python_versions.py` with every CPython 3.10–3.15 at hand
     (`--python PATH` adds one). It exits with status 1 when any result differs.
   - Optional, after C changes: `python tools/native_sanitizer.py` runs the native tests
     under ASan and UBSan in a Linux container (needs Docker).
5. Build and inspect: `python -m build`, then `python -m twine check --strict dist/*`, and
   check the wheel and sdist contents. Release wheels come from the "Engine and wheels"
   workflow (`.github/workflows/release.yml`), which only starts by hand: Actions,
   "Engine and wheels", Run workflow. Run it on `main` first: it builds and caches the
   engines and builds and tests every wheel. Then push the tag `vX.Y.Z` and run it again
   with that tag selected: the run reuses the cached engines and attaches wheels, sdist
   and engine archives to a pre-release. Each wheel bundles the pdfnora engine and the
   native layout core and requires no pypdfium2; the sdist never contains the engine and
   installs on pypdfium2 (as pure Python where no C compiler is available). For a local
   Windows x64 wheel, set `PDFNORA_ENGINE_BINARY` to the engine (see
   `pdfium/README.md`) and check that `pdfnora/_pdfium/_raw/pdfnora_pdfium.dll` and
   `pdfnora/_pdfium/licenses/` are in it.
   Wheels live on the release page only. Do not commit them: every release would add
   its wheels to the history for good (`wheels/` is ignored, and `MANIFEST.in` prunes it
   from the sdist). Machines that need one take it with `tools/install_wheel.py`.
6. Provenance is recorded in `NOTICE`. No formal clean-room process is claimed.
   Confirm that the copyright holders of the adapted code agree to the stated license
   before the first public release.

## Node.js package

From the repository root, pass the `verification.json` that sits alongside the five PDFium engine archives:

```sh
python npm/prepare_engines.py path/to/verification.json
npm pack ./npm
```

Staging validates the archive and binary checksums and copies the platform licenses. Packing checks the staged engines again. The packed `vendor/engines.json` records the engine source revision, build run, and hashes.

Before publishing, install the generated tarball in a clean consumer project and run the README example against a local PDF. The local install command for version 0.6.1 is `npm install ./nora-pdf-0.6.1.tgz`.

## Engine parity

`tests/test_engine_parity.py` runs the same calls once with the bundled engine and once
with pypdfium2, and requires identical results apart from the engine string: the
text-only paths (`analyze_pdf`, `extract` without tables, renders or images), full loads
(`extract` with tables, `Page.get_text("words")`, `Page.find_tables()`) and exports with
page renders and images.

- Locally: `python -m pip install pypdfium2==5.14.0`, then
  `python -m pytest tests/test_engine_parity.py -q` (about 15 s). It skips without the
  engine binary next to the bindings (see `pdfium/README.md`) or without pypdfium2, and
  skips each published document that is not cached in `.venv/web-real-corpus`
  (`python benchmarks/web_corpus.py --download --manifest docs/<manifest>.json`).
- In the manual "Engine and wheels" workflow it runs with the suite on every wheel. The
  "Build and test wheels" step installs pypdfium2 at `PYPDFIUM2_VERSION`, the release the
  bindings come from, for the tests only. Runners have no cached documents, so there it
  compares the synthetic PDFs.
- A difference fails the case and call that show it. Record a known one in
  `DIFFERENCES` in that file: the case then runs as a strict xfail.
