# SPDX-License-Identifier: Apache-2.0
"""Reproducible synthetic OCR, isolation and native-path resource measurements.

    python benchmarks/resilience.py --tesseract /path/to/tesseract --tessdata-dir /path/to/tessdata

Requires the test dependencies and psutil (benchmark instrumentation only).
No private PDFs, network access or model downloads. JSON goes to stdout.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

ENGLISH = "LOCAL OCR TEST 12345\nAccurate local document reading."
KOREAN = "안전한 문서 처리와 정확한 글자 인식\n로컬 환경에서 빠르게 처리합니다."


def _scan(path, text, font):
    from PIL import Image, ImageDraw, ImageFont
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    with Image.new("L", (1600, 2200), "white") as image:
        draw = ImageDraw.Draw(image)
        font = ImageFont.truetype(str(font), 48)
        for number, line in enumerate(text.splitlines()):
            draw.text((120, 250 + number * 110), line, font=font, fill="black")
        pdf = canvas.Canvas(str(path), pagesize=(600, 825))
        pdf.drawImage(ImageReader(image), 0, 0, width=600, height=825)
        pdf.save()


def _cer(expected, actual):
    # CER here ignores whitespace and case; punctuation and digits still count.
    normalize = lambda value: re.sub(r"\s+", "", value).casefold()
    expected, actual = normalize(expected), normalize(actual)
    row = list(range(len(actual) + 1))
    for i, a in enumerate(expected, 1):
        next_row = [i]
        for j, b in enumerate(actual, 1):
            next_row.append(min(next_row[-1] + 1, row[j] + 1, row[j - 1] + (a != b)))
        row = next_row
    return row[-1] / max(1, len(expected))


def _child(args):
    import sailing_pdf
    settings = sailing_pdf.Settings(tesseract_command=args.tesseract,
        tessdata_dir=args.tessdata_dir, ocr_languages="kor+eng" if args.case == "korean" else "eng",
        ocr="off" if args.case == "native_off" else "auto")
    started = time.perf_counter()
    result = sailing_pdf.extract(args.input, settings=settings, tables=False,
                                  isolated=args.case == "isolated")
    payload = {"seconds": round(time.perf_counter() - started, 4), "pages": len(result.pages),
               "warnings": sorted({w for page in result.pages for w in page.diagnostics.warnings})}
    if args.case in ("english", "korean"):
        payload["cer"] = _cer(KOREAN if args.case == "korean" else ENGLISH, result.text)
        payload["recognized"] = result.text
    print(json.dumps(payload, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tesseract", default="tesseract")
    parser.add_argument("--tessdata-dir")
    parser.add_argument("--font", type=Path, default=Path("C:/Windows/Fonts/malgun.ttf")
                        if os.name == "nt" else Path("/usr/share/fonts/truetype/nanum/NanumGothic.ttf"))
    parser.add_argument("--case", help=argparse.SUPPRESS)
    parser.add_argument("--input", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.case:
        _child(args)
        return
    import psutil
    import sailing_pdf
    from reportlab.pdfgen import canvas

    rows = []
    with tempfile.TemporaryDirectory(prefix="sailing-benchmark-") as directory:
        directory = Path(directory)
        native = directory / "native.pdf"
        pdf = canvas.Canvas(str(native))
        for page in range(100):
            pdf.setFont("Helvetica", 10)
            for line in range(40):
                pdf.drawString(50, 780 - line * 17,
                               f"Page {page:03d} line {line:02d}: fast native text extraction.")
            pdf.showPage()
        pdf.save()
        english, korean = directory / "english.pdf", directory / "korean.pdf"
        _scan(english, ENGLISH, args.font)
        _scan(korean, KOREAN, args.font)
        for case, path in (("native_off", native), ("native_auto", native),
                           ("english", english), ("korean", korean), ("isolated", english)):
            command = [sys.executable, str(Path(__file__).resolve()), "--case", case,
                       "--input", str(path), "--tesseract", args.tesseract]
            if args.tessdata_dir:
                command.extend(["--tessdata-dir", args.tessdata_dir])
            process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            monitor = psutil.Process(process.pid)
            peak = 0
            while process.poll() is None:
                try:
                    rss = 0
                    for child in [monitor, *monitor.children(recursive=True)]:
                        try:
                            rss += child.memory_info().rss
                        except psutil.NoSuchProcess:
                            pass
                    peak = max(peak, rss)
                except psutil.NoSuchProcess:
                    pass
                time.sleep(0.01)
            stdout, stderr = process.communicate()
            if process.returncode:
                raise RuntimeError(stderr.decode("utf-8", errors="replace"))
            rows.append({"case": case, **json.loads(stdout), "peak_tree_rss_mib": round(peak / 2**20, 1)})
    version = subprocess.run([args.tesseract, "--version"], capture_output=True, check=True,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0).stdout.decode().splitlines()[0]
    models = {}
    if args.tessdata_dir:
        for lang in ("eng", "kor"):
            path = Path(args.tessdata_dir, lang + ".traineddata")
            if path.is_file():
                models[lang] = hashlib.sha256(path.read_bytes()).hexdigest()
    print(json.dumps({"python": platform.python_version(), "platform": platform.system(),
        "tesseract": version, "model_sha256": models,
        "machine": platform.machine(), "engine": sailing_pdf.engine_info(),
        "measurement": "10 ms sampled aggregate RSS, cold subprocess per case; synthetic clean scans; "
                       "CER ignores whitespace/case; timings exclude imports but include OCR subprocess startup",
        "cases": rows}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
