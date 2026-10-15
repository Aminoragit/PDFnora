# SPDX-License-Identifier: Apache-2.0
"""Wall-clock comparison on your own PDFs (sailing_pdf vs PyMuPDF, if installed).

Each measurement runs in a fresh process. Only timings are printed, never content.

    python benchmarks/speed.py a.pdf b.pdf --workers 8
    pip install pymupdf    # optional comparison

Scenarios:
  text    - plain text (PyMuPDF get_text / sailing_pdf.analyze_pdf, or
            extract(tables=False, workers=N) when --workers is given)
  tables  - text and tables (get_text + find_tables / sailing_pdf.extract)
  export  - text, tables, 96 DPI page PNGs and embedded images written to disk
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def measure(engine: str, scenario: str, path: Path, workers: int) -> float:
    if engine == "pymupdf":
        import pymupdf
    else:
        sys.path.insert(0, str(ROOT))
        import sailing_pdf
    started = time.perf_counter()  # Imports excluded: they are a one-off cost.
    if engine == "pymupdf":
        with pymupdf.open(path) as document, tempfile.TemporaryDirectory() as temporary:
            for number, page in enumerate(document):
                if scenario == "text":
                    page.get_text()
                    continue
                page.get_text("blocks")
                for table in page.find_tables().tables:
                    table.extract()
                if scenario == "export":
                    for info in page.get_images(full=True):
                        image = document.extract_image(info[0])
                        if image:
                            Path(temporary, f"{number}-{info[0]}.{image['ext']}").write_bytes(image["image"])
                    Path(temporary, f"{number}.png").write_bytes(page.get_pixmap(dpi=96).tobytes("png"))
    else:
        if scenario == "text" and workers > 1:
            sailing_pdf.extract(path, tables=False, workers=workers)
        elif scenario == "text":
            sailing_pdf.analyze_pdf(path)
        elif scenario == "tables":
            sailing_pdf.extract(path, workers=workers)
        else:
            with tempfile.TemporaryDirectory() as temporary:
                sailing_pdf.extract(path, Path(temporary) / "out", workers=workers)
    return time.perf_counter() - started


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("pdf", nargs="+", type=Path)
    parser.add_argument("--workers", type=int, default=1, help="sailing_pdf worker processes")
    parser.add_argument("--measure", nargs=3, metavar=("ENGINE", "SCENARIO", "WORKERS"),
                        help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.measure:
        engine, scenario, workers = args.measure
        print(json.dumps(measure(engine, scenario, args.pdf[0], int(workers))))
        return
    engines = (["pymupdf", "sailing_pdf"] if importlib.util.find_spec("pymupdf")
               else ["sailing_pdf"])
    print(f"{'file':28} {'scenario':8}" + "".join(f"{engine:>14}" for engine in engines))
    for path in args.pdf:
        for scenario in ("text", "tables", "export"):
            cells = []
            for engine in engines:
                process = subprocess.run([sys.executable, __file__, str(path), "--measure", engine,
                                          scenario, str(args.workers)],
                                         capture_output=True, text=True)
                # PyMuPDF may print notices on stdout; the timing is the last line.
                lines = process.stdout.strip().splitlines()
                cells.append(f"{json.loads(lines[-1]):13.2f}s" if process.returncode == 0 and lines
                             else f"{'failed':>14}")
            print(f"{path.name[:28]:28} {scenario:8}" + "".join(cells))


if __name__ == "__main__":
    main()
