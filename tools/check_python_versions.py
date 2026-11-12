# SPDX-License-Identifier: Apache-2.0
"""Check that sailing_pdf behaves the same on every CPython it supports (3.10-3.15).

Each interpreter runs this file again as a child process (``--child``), once per mode:

* ``native``: the package as it configures itself (bundled engine, C layout core);
* ``pure``: ``SAILING_PDF_PURE_PYTHON=1``, the pure-Python layout core;
* ``pypdfium2``: ``SAILING_PDF_ENGINE=pypdfium2``, the fallback engine (skipped when
  pypdfium2 is not installed for that interpreter).

A child reports its interpreter (version, free-threading, Unicode database, Pillow,
tesserocr and pypdfium2 versions, whether the tesserocr OCR runtime loads),
``sailing_pdf.engine_info()`` and the native module it loaded (file name and SHA-256).
It extracts a synthetic document built here without any dependency (a title, two text
columns and a ruled table per page) and every ``--pdf``: ``Page.extract().to_dict()``,
``get_text("words")`` and ``find_tables()`` per page, as canonical JSON (sorted keys,
UTF-8). It also checks that ``extract(workers=2)`` gives the same result as ``workers=1``
on a 32-page synthetic document, and reports any warning raised from sailing_pdf's own
code (a DeprecationWarning there names an API a later Python may remove). The
native-mode child first compiles every ``.py`` file of the checkout (sailing_pdf/,
tests/, tools/, benchmarks/) with its interpreter and reports syntax errors and
compile-time warnings.

The report is a table per interpreter, then the comparisons: native against pure on each
interpreter, and every mode across interpreters, byte for byte.

Usage::

    python tools/check_python_versions.py
        # interpreters from ``py -0p`` on Windows, python3.10 ... python3.15 elsewhere
    python tools/check_python_versions.py --python build/pyenvs/py310/Scripts/python.exe \\
        --python build/pyenvs/py314/Scripts/python.exe
    python tools/check_python_versions.py --pdf ".venv/web-real-corpus/kdi-outlook.pdf:1-5,113" \\
        --pdf ".venv/web-real-corpus/tempo-paired.pdf:2:auto" --dump build/versions
    python tools/check_python_versions.py --installed --python venv/bin/python

``--pdf PATH[:PAGES][:OCR]`` takes one-based pages (``1-3,113``; all pages when left out)
and ``Settings.ocr`` (off, the default, auto or force). ``--tesseract tesseract`` sets
``Settings.tesseract_command`` so that every interpreter runs the same external Tesseract
(OCR results depend on the Tesseract build; by default each interpreter uses tesserocr, or
the external fallback where tesserocr does not load). ``--dump DIR`` writes each canonical
JSON to ``DIR/<interpreter>/<mode>/<document>.json`` for diffing. ``--installed`` checks the
package installed for each interpreter instead of this checkout (nothing is compiled
then). ``--json FILE`` saves the whole report. The exit status is 1 when any check fails.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIRS = ("sailing_pdf", "tests", "tools", "benchmarks")
MODES = {"native": {}, "pure": {"SAILING_PDF_PURE_PYTHON": "1"},
         "pypdfium2": {"SAILING_PDF_ENGINE": "pypdfium2"}}
OCR_MODES = ("off", "auto", "force")
PAGES = re.compile(r"all|\d+(-\d+)?(,\d+(-\d+)?)*")
SUPPORTED = range(10, 16)  # CPython 3.10 ... 3.15


# --------------------------------------------------------------- synthetic input

def synthetic_pdf(pages: int) -> bytes:
    """A small PDF in the standard Helvetica fonts: per page a title, two columns of ten
    numbered lines and a ruled 4x3 table. Written by hand, so every interpreter gets the
    same bytes without reportlab or any other dependency."""
    objects: list[bytes] = []

    def add(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    regular = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica "
                  b"/Encoding /WinAnsiEncoding >>")
    bold = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold "
               b"/Encoding /WinAnsiEncoding >>")
    tree = add(b"")  # the page tree, filled in once the pages are known
    kids = []
    for page in range(pages):
        ops = ["BT /F2 15 Tf 160 805 Td (Study of Independent PDF Reading Order) Tj ET"]
        for column, x in enumerate((50, 325)):
            for row in range(10):
                number = page * 20 + column * 10 + row + 1
                ops.append(f"BT /F1 9 Tf {x} {767 - row * 16} Td "
                           f"(Article {number:03d}. Each column must keep its ordering.) Tj ET")
        ops.append("0.8 w")
        ops += [f"{x} 440 m {x} 560 l S" for x in (50, 200, 350, 500)]
        ops += [f"50 {y} m 500 {y} l S" for y in (560, 530, 500, 470, 440)]
        for row in range(4):
            for column in range(3):
                ops.append(f"BT /F1 10 Tf {60 + column * 150} {540 - row * 30} Td "
                           f"(Cell-{page}-{row}-{column}) Tj ET")
        stream = "\n".join(ops).encode("ascii")
        content = add(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream))
        kids.append(add(b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 595.28 841.89] "
                        b"/Resources << /Font << /F1 %d 0 R /F2 %d 0 R >> >> /Contents %d 0 R >>"
                        % (tree, regular, bold, content)))
    objects[tree - 1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (
        b" ".join(b"%d 0 R" % kid for kid in kids), len(kids))
    catalog = add(b"<< /Type /Catalog /Pages %d 0 R >>" % tree)
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1, catalog, xref)
    return bytes(out)


# ------------------------------------------------------------------- the child

def canonical(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def _compile_sources(roots: list[str]) -> dict:
    import warnings

    report: dict = {"files": 0, "errors": [], "warnings": []}
    for root in roots:
        base = Path(root)
        for path in sorted(base.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            report["files"] += 1
            name = f"{base.name}/{path.relative_to(base).as_posix()}"
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                try:
                    compile(path.read_bytes(), str(path), "exec", dont_inherit=True)
                except SyntaxError as error:
                    report["errors"].append(f"{name}:{error.lineno}: {error.msg}")
            report["warnings"] += [f"{name}:{item.lineno}: {item.category.__name__}: "
                                   f"{item.message}" for item in caught]
    return report


def _interpreter() -> dict:
    import platform
    import sysconfig
    import unicodedata
    from importlib import metadata

    def installed(name):
        try:
            return metadata.version(name)
        except metadata.PackageNotFoundError:
            return None

    gil = getattr(sys, "_is_gil_enabled", None)
    # The OCR runtime runs in its own process (sailing_pdf._tesseract); load it the same way.
    probe = subprocess.run([sys.executable, "-c", "import tesserocr"], capture_output=True,
                           encoding="utf-8", errors="replace", check=False,
                           env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    ocr_runtime = "tesserocr" if probe.returncode == 0 else (
        probe.stderr.strip().splitlines() or ["tesserocr does not load"])[-1][:120]
    return {"version": platform.python_version(), "implementation": sys.implementation.name,
            "executable": sys.executable, "platform": sysconfig.get_platform(),
            "free_threaded": bool(sysconfig.get_config_var("Py_GIL_DISABLED")),
            "gil_enabled": gil() if gil else True, "unicode": unicodedata.unidata_version,
            "ocr_runtime": ocr_runtime,
            "packages": {name: installed(name) for name in ("pillow", "tesserocr", "pypdfium2")}}


def _page_record(page) -> dict:
    from dataclasses import asdict

    result = page.extract()
    words = page.get_text("words")
    tables = page.find_tables()
    return {"page": result.to_dict(), "words": words,
            "tables": [asdict(table) for table in tables], "table_warnings": list(tables.warnings)}


def _document(sailing_pdf, spec: dict, dump: Path | None, tesseract: str) -> dict:
    source = synthetic_pdf(spec["synthetic"]) if spec.get("synthetic") else spec["path"]
    # A generous OCR deadline: a loaded machine must not turn into a different result.
    settings = sailing_pdf.Settings(ocr=spec["ocr"], ocr_timeout=600.0, tesseract_command=tesseract)
    started = time.perf_counter()
    records = []
    with sailing_pdf.open(source, settings=settings) as document:
        indices = spec["pages"] if spec["pages"] is not None else range(len(document))
        for index in indices:
            records.append([index, _page_record(document[index])])
    text = canonical(records)
    if dump is not None:
        dump.mkdir(parents=True, exist_ok=True)
        (dump / f"{spec['name']}.json").write_bytes(text)
    return {"sha256": hashlib.sha256(text).hexdigest(), "seconds": round(time.perf_counter() - started, 2),
            "pages": {str(index): hashlib.sha256(canonical(record)).hexdigest()
                      for index, record in records}}


def _workers(sailing_pdf) -> dict:
    data = synthetic_pdf(32)  # 16 pages per worker are needed for a second worker
    started = time.perf_counter()
    one = canonical(sailing_pdf.extract(data, workers=1).to_dict())
    two = canonical(sailing_pdf.extract(data, workers=2).to_dict())
    return {"equal": one == two, "sha256": hashlib.sha256(one).hexdigest(),
            "seconds": round(time.perf_counter() - started, 2)}


def child() -> None:
    import warnings

    job = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    if job["repo"]:
        sys.path.insert(0, job["repo"])
    report: dict = {"interpreter": _interpreter(), "errors": []}
    if job["compile"]:
        report["compile"] = _compile_sources(job["compile"])
    if job["mode"] == "pypdfium2":
        import importlib.util

        if importlib.util.find_spec("pypdfium2") is None:
            report["skipped"] = "pypdfium2 is not installed"
            sys.stdout.write(json.dumps(report))
            return
    # Every warning is recorded; those raised from sailing_pdf's own code are reported
    # (a DeprecationWarning there is an API a later Python version may remove).
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        _child_checks(job, report)
    package = report.get("package")
    report["warnings"] = sorted({
        f"{Path(item.filename).name}:{item.lineno}: {item.category.__name__}: {item.message}"
        for item in caught
        if package and os.path.normcase(os.path.abspath(item.filename)).startswith(package)})
    sys.stdout.write(json.dumps(report))


def _child_checks(job: dict, report: dict) -> None:
    try:
        import sailing_pdf
        from sailing_pdf import paper_columnfix
    except Exception as error:  # an unsupported interpreter reports instead of crashing
        report["errors"].append(f"import sailing_pdf: {type(error).__name__}: {error}")
        return
    native = paper_columnfix._native
    report["package"] = os.path.normcase(os.path.abspath(os.path.dirname(sailing_pdf.__file__)))
    report["engine_info"] = sailing_pdf.engine_info()
    gil = getattr(sys, "_is_gil_enabled", None)  # a free-threaded build may turn it back on
    report["gil_after_import"] = gil() if gil else True
    report["native_module"] = None if native is None else {
        "file": Path(native.__file__).name,
        "sha256": hashlib.sha256(Path(native.__file__).read_bytes()).hexdigest()}
    dump = Path(job["dump"]) if job["dump"] else None
    report["documents"] = {}
    for spec in job["documents"]:
        try:
            report["documents"][spec["name"]] = _document(sailing_pdf, spec, dump, job["tesseract"])
        except Exception as error:
            report["errors"].append(f"{spec['name']}: {type(error).__name__}: {error}")
    if job["workers"]:
        try:
            report["workers"] = _workers(sailing_pdf)
        except Exception as error:
            report["errors"].append(f"workers: {type(error).__name__}: {error}")


# ------------------------------------------------------------------ the parent

def discover() -> list[str]:
    """CPython 3.10-3.15 interpreters: the py launcher's list on Windows, PATH elsewhere."""
    found = []
    if os.name == "nt" and shutil.which("py"):
        listing = subprocess.run(["py", "-0p"], capture_output=True, text=True, check=False).stdout
        for line in listing.splitlines():
            match = re.match(r"\s*-(?:V:)?3\.(\d+)(t?)\S*\s+(?:\*\s+)?(.+?)\s*$", line)
            if match and int(match.group(1)) in SUPPORTED and Path(match.group(3)).is_file():
                found.append(match.group(3))
    else:
        for minor in SUPPORTED:
            for name in (f"python3.{minor}", f"python3.{minor}t"):
                path = shutil.which(name)
                if path:
                    found.append(path)
    unique, seen = [], set()
    for path in found:
        key = os.path.normcase(os.path.realpath(path))
        if key not in seen:
            seen.add(key)
            unique.append(path)
    return unique


def parse_pdf(spec: str) -> dict:
    path, pages, ocr = spec, None, "off"
    head, separator, tail = path.rpartition(":")
    if separator and tail in OCR_MODES:
        path, ocr = head, tail
    head, separator, tail = path.rpartition(":")
    if separator and PAGES.fullmatch(tail):
        path, pages = head, tail
    if not Path(path).is_file():
        raise SystemExit(f"--pdf: no such file: {path}")
    indices = None
    if pages not in (None, "all"):
        indices = []
        for part in pages.split(","):
            first, _, last = part.partition("-")
            indices += range(int(first) - 1, int(last or first))
    name = Path(path).stem + ("" if pages in (None, "all") else "-p" + pages.replace(",", "_"))
    return {"name": name + ("" if ocr == "off" else f"-ocr-{ocr}"), "path": str(Path(path).resolve()),
            "pages": indices, "ocr": ocr}


def probe(python: str) -> dict | None:
    code = ("import json, platform, sys, sysconfig; print(json.dumps([platform.python_version(), "
            "sys.implementation.name, bool(sysconfig.get_config_var('Py_GIL_DISABLED'))]))")
    try:
        done = subprocess.run([python, "-c", code], capture_output=True, text=True, timeout=60,
                              check=False)
        version, implementation, free_threaded = json.loads(done.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    major, minor = (int(part) for part in version.split(".")[:2])
    tag = f"{'cp' if implementation == 'cpython' else implementation}{major}{minor}"
    return {"python": python, "version": version, "label": tag + ("t" if free_threaded else ""),
            "supported": implementation == "cpython" and major == 3 and minor in SUPPORTED}


def run_child(target: dict, mode: str, job: dict, timeout: float) -> dict:
    env = {key: value for key, value in os.environ.items()
           if key not in ("SAILING_PDF_PURE_PYTHON", "SAILING_PDF_ENGINE", "PYTHONPATH")}
    env.update(MODES[mode], PYTHONIOENCODING="utf-8")
    job = dict(job, mode=mode, compile=job["compile"] if mode == "native" else [],
               dump=str(Path(job["dump"], target["label"], mode)) if job["dump"] else None)
    started = time.perf_counter()
    try:
        done = subprocess.run([target["python"], str(Path(__file__).resolve()), "--child"],
                              input=json.dumps(job).encode("utf-8"), capture_output=True,
                              env=env, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return {"errors": [f"timed out after {timeout:.0f} s"]}
    try:
        report = json.loads(done.stdout.decode("utf-8"))
    except ValueError:
        tail = done.stderr.decode("utf-8", "replace").strip().splitlines()[-3:]
        return {"errors": [f"exit {done.returncode}: " + " | ".join(tail)]}
    report["seconds"] = round(time.perf_counter() - started, 1)
    return report


def groups(values: dict[str, str | None]) -> list[list[str]]:
    """Labels grouped by equal value, in first-seen order."""
    seen: dict = {}
    for label, value in values.items():
        seen.setdefault(value, []).append(label)
    return list(seen.values())


def compare(targets: list[dict], reports: dict, documents: list[str],
            modes: list[str], *, workers: bool = True) -> tuple[list[str], bool]:
    lines, ok = [], True
    for target in targets:
        native, pure = reports[target["label"], "native"], reports[target["label"], "pure"]
        for name in documents:
            a = native.get("documents", {}).get(name, {}).get("sha256")
            b = pure.get("documents", {}).get(name, {}).get("sha256")
            if a is None or a != b:
                ok = False
                lines.append(f"  {target['label']} {name}: native and pure-Python results differ")
    if ok:
        lines.append("  native == pure-Python on every interpreter and document")
    for mode in modes:
        for name in documents + (["workers"] if workers else []):
            values = {}
            for target in targets:
                report = reports[target["label"], mode]
                if "skipped" in report:
                    continue
                item = report.get("workers") if name == "workers" else report.get("documents", {}).get(name)
                values[target["label"]] = item.get("sha256") if item else None
            if not values:
                continue
            split = groups(values)
            if len(split) == 1 and None not in values.values():
                lines.append(f"  {mode:9} {name}: identical on {', '.join(split[0])}")
                continue
            ok = False
            pages = _differing_pages(reports, mode, name, list(values)) if name != "workers" else []
            lines.append(f"  {mode:9} {name}: DIFFERS " + " | ".join(", ".join(g) for g in split)
                         + (f" (pages {', '.join(pages)})" if pages else ""))
    return lines, ok


def _differing_pages(reports: dict, mode: str, name: str, labels: list[str]) -> list[str]:
    pages: dict[str, set] = {}
    for label in labels:
        for page, digest in reports[label, mode].get("documents", {}).get(name, {}).get("pages", {}).items():
            pages.setdefault(page, set()).add(digest)
    return [str(int(page) + 1) for page, digests in pages.items() if len(digests) > 1]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--python", action="append", default=[],
                        help="interpreter to check (repeat); default: discovered 3.10-3.15")
    parser.add_argument("--pdf", action="append", default=[], help="PATH[:PAGES][:OCR] (repeat)")
    parser.add_argument("--modes", default=",".join(MODES), help="comma-separated, default: all")
    parser.add_argument("--installed", action="store_true",
                        help="check the installed package, not this checkout")
    parser.add_argument("--dump", help="directory for the canonical JSON of every result")
    parser.add_argument("--tesseract", default="auto",
                        help="Settings.tesseract_command for OCR pages (default: auto)")
    parser.add_argument("--skip-workers", action="store_true",
                        help="reuse existing worker evidence and compare selected layouts only")
    parser.add_argument("--json", help="write the full report to this file")
    parser.add_argument("--jobs", type=int, default=3, help="interpreters checked at once")
    parser.add_argument("--timeout", type=float, default=1800, help="seconds per child")
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.child:
        child()
        return 0
    if hasattr(sys.stdout, "reconfigure"):  # localized OS messages on a narrow console
        sys.stdout.reconfigure(errors="replace")
    modes = [mode for mode in args.modes.split(",") if mode]
    unknown = sorted(set(modes) - set(MODES))
    if unknown or "native" not in modes:
        parser.error(f"--modes must include native and only use {', '.join(MODES)}")
    pythons = args.python or discover()
    if not pythons:
        parser.error("no interpreter found; pass --python")
    targets, labels = [], set()
    for python in pythons:
        target = probe(python)
        if target is None:
            print(f"skipped {python}: does not run", file=sys.stderr)
            continue
        if not target["supported"]:
            print(f"note: {python} is {target['label']} {target['version']}, outside CPython 3.10-3.15",
                  file=sys.stderr)
        while target["label"] in labels:
            target["label"] += "+"
        labels.add(target["label"])
        targets.append(target)
    documents = [{"name": "synthetic", "synthetic": 3, "pages": None, "ocr": "off"}]
    documents += [parse_pdf(spec) for spec in args.pdf]
    job = {"repo": None if args.installed else str(ROOT), "documents": documents,
           "compile": [] if args.installed else [str(ROOT / d) for d in SOURCE_DIRS if (ROOT / d).is_dir()],
           "workers": not args.skip_workers, "dump": str(Path(args.dump).resolve()) if args.dump else None,
           "tesseract": args.tesseract}
    run_modes = [mode for mode in MODES if mode in modes]
    if "pure" not in run_modes:
        run_modes.insert(1, "pure")  # the native/pure parity is always checked
    work = [(target, mode) for target in targets for mode in run_modes]
    with ThreadPoolExecutor(max(1, args.jobs)) as pool:
        done = list(pool.map(lambda item: run_child(item[0], item[1], job, args.timeout), work))
    reports = {(target["label"], mode): report for (target, mode), report in zip(work, done)}

    ok = True
    print(f"{'python':8} {'version':8} {'compile':12} {'engine':34} {'native core':22} "
          f"{'text-only':9} {'workers':7} seconds")
    for target in targets:
        report = reports[target["label"], "native"]
        info = report.get("engine_info") or {}
        built = report.get("compile")
        compiled = "-" if built is None else (
            f"{built['files']} ok" if not built["errors"] and not built["warnings"]
            else f"{len(built['errors'])}E {len(built['warnings'])}W")
        module = report.get("native_module")
        native = f"{module['file']} {module['sha256'][:8]}" if module else "no"
        workers = report.get("workers", {}).get("equal")
        print(f"{target['label']:8} {target['version']:8} {compiled:12} {info.get('engine', '-')[:34]:34} "
              f"{native:22} {info.get('text_only_parsing', '-')!s:9} "
              f"{'ok' if workers else 'FAIL' if workers is False else '-':7} "
              f"{sum(reports[target['label'], m].get('seconds', 0) for m in run_modes):.0f}")
        for mode in run_modes:
            for error in reports[target["label"], mode].get("errors", []):
                ok = False
                print(f"  {mode}: {error}")
            for warning in reports[target["label"], mode].get("warnings", []):
                ok = False
                print(f"  {mode}: warning from sailing_pdf: {warning}")
        if built:
            for problem in built["errors"] + built["warnings"]:
                ok = False
                print(f"  compile: {problem}")
        ok = ok and bool(info) and workers is not False
        pure = reports[target["label"], "pure"].get("engine_info")
        if pure is not None and pure.get("native_core") is not False:
            ok = False
            print("  pure: SAILING_PDF_PURE_PYTHON=1 did not switch the native core off")
    print("\ninterpreters:")
    for target in targets:
        interpreter = reports[target["label"], "native"].get("interpreter", {})
        packages = ", ".join(f"{k} {v}" for k, v in interpreter.get("packages", {}).items() if v)
        print(f"  {target['label']:8} unicode {interpreter.get('unicode', '?'):7} {packages}  {target['python']}")
        if interpreter.get("ocr_runtime", "tesserocr") != "tesserocr":
            print(f"  {'':8} OCR runtime: {interpreter['ocr_runtime']} "
                  "(OCR pages use the external tesseract fallback)")
        if interpreter.get("free_threaded") and reports[target["label"], "native"].get("gil_after_import"):
            print(f"  {'':8} free-threaded build: importing sailing_pdf turned the GIL on "
                  "(the native core does not declare Py_mod_gil)")
    lines, same = compare(targets, reports, [spec["name"] for spec in documents], run_modes,
                          workers=not args.skip_workers)
    print("\ncomparisons:")
    print("\n".join(lines))
    ok = ok and same
    if args.json:
        Path(args.json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json).write_text(json.dumps(
            {"targets": targets, "documents": documents,
             "reports": {f"{label}/{mode}": report for (label, mode), report in reports.items()}},
            indent=1), encoding="utf-8")
    print("\nresult:", "everything matches" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
