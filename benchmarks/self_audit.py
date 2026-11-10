# SPDX-License-Identifier: Apache-2.0
"""Adversarial, ground-truth PDF/OCR audit, independent of the unit-test fixtures.

python benchmarks/self_audit.py --output docs/self-audit-before.json --keep .venv/audit

Only generated documents are used. Each item has an explicit intended reading
rank. Missing/duplicated items are counted separately from pairwise order, so
omitting a column cannot manufacture a perfect order score. psutil is optional
instrumentation, never a library runtime dependency.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import platform
import random
import re
import statistics
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


@dataclass(frozen=True)
class Fixture:
    name: str
    path: Path
    expected: tuple[int, ...]
    category: str
    template: str = "Item {}. Read this line in order."
    languages: str = "eng"
    sentences: tuple[str, ...] = ()


def _font(size):
    import reportlab
    from PIL import ImageFont
    candidates = (Path("C:/Windows/Fonts/arial.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
        Path(reportlab.__file__).parent / "fonts" / "Vera.ttf")
    return ImageFont.truetype(str(next(p for p in candidates if p.is_file())), size)


def fixtures(directory, korean_font=None):
    """A fixed, reproducible test split. Text positions encode intended order."""
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    output = []
    for columns in (1, 2, 3):
        for kind in ("native", "scan", "skew", "blur", "jpeg", "dense", "lowres"):
            name = f"{kind}_{columns}col"
            width, height = 1800, 2400
            image = Image.new("L", (width, height), "white")
            draw = ImageDraw.Draw(image)
            draw.text((80, 60), "Document reading order audit", font=_font(40), fill=0)
            operations, expected = [], []
            row_count = 38 if kind == "dense" else 16
            font_size = (31 if columns == 3 else 30) if kind == "dense" else 25 if columns == 3 else 30
            for col in range(columns):
                x = 90 + col * (width - 160) / columns
                for row in range(row_count):
                    token = 101 + col * row_count + row
                    text = f"Item {token}. Read this line in order."
                    operations.append((x, 230 + row * (48 if kind == "dense" else 75), text))
                    expected.append(token)
            for x, y, text in operations:
                draw.text((x, y), text, font=_font(font_size), fill=0)
            if kind == "lowres":
                reduced = image.resize((600, 800), Image.Resampling.LANCZOS)
                image.close()
                image = reduced
            if kind == "skew":
                rotated = image.rotate(3, resample=Image.Resampling.BICUBIC, fillcolor=255)
                image.close()
                image = rotated
            if kind == "blur":
                blurred = image.filter(ImageFilter.GaussianBlur(0.75))
                image.close()
                image = blurred
            if kind == "jpeg":
                with io.BytesIO() as stream:
                    image.save(stream, format="JPEG", quality=45)
                    stream.seek(0)
                    with Image.open(stream) as compressed:
                        image.close()
                        image = compressed.convert("L")
            path = directory / f"{name}.pdf"
            doc = canvas.Canvas(str(path), pagesize=(600, 800))
            if kind == "native":
                random.Random(73).shuffle(operations)
                doc.setFont("Helvetica", 10 if columns < 3 else 8)
                for x, y, text in operations:
                    doc.drawString(x / 3, 800 - y / 3, text)
            else:
                doc.drawImage(ImageReader(image), 0, 0, width=600, height=800)
            doc.save()
            image.close()
            output.append(Fixture(name, path, tuple(expected), kind))
    # A native header longer than the old 64-character OCR cutoff, plus a scan.
    path = directory / "hybrid_header.pdf"
    with Image.new("L", (1600, 1800), "white") as image:
        draw = ImageDraw.Draw(image)
        for row in range(12):
            draw.text((100, 140 + row * 100), f"Item {401 + row}. Recover the scanned body.",
                      font=_font(34), fill=0)
        doc = canvas.Canvas(str(path), pagesize=(600, 800))
        doc.setFont("Helvetica", 10)
        for row in range(3):
            doc.drawString(40, 760 - row * 18,
                "A native header with enough text to exceed the former OCR cutoff.")
        doc.drawImage(ImageReader(image), 25, 40, width=550, height=620)
        doc.save()
    output.append(Fixture("hybrid_header", path, tuple(range(401, 413)), "hybrid",
                          "Item {}. Recover the scanned body."))
    # Two rows of panel containers separated by a strong rule.
    path = directory / "four_panels.pdf"
    with Image.new("L", (1800, 2400), "white") as image:
        draw = ImageDraw.Draw(image)
        draw.line((50, 1150, 1750, 1150), fill=0, width=5)
        expected = []
        for panel, (x, y) in enumerate(((70, 100), (950, 100), (70, 1300), (950, 1300))):
            draw.rectangle((x, y, x + 760, y + 850), outline=0, width=5)
            for row in range(5):
                token = 501 + panel * 5 + row
                draw.text((x + 40, y + 80 + row * 100), f"Item {token}. Complete this panel.",
                          font=_font(30), fill=0)
                expected.append(token)
        doc = canvas.Canvas(str(path), pagesize=(600, 800))
        doc.drawImage(ImageReader(image), 0, 0, width=600, height=800)
        doc.save()
    output.append(Fixture("four_panels", path, tuple(expected), "panels", "Item {}. Complete this panel."))
    if korean_font and korean_font.is_file():
        template = "Item {}. 문서의 순서와 내용을 확인합니다."
        for columns in (1, 2):
            path = directory / f"korean_{columns}col.pdf"
            expected = []
            with Image.new("L", (1800, 2400), 255) as image:
                draw = ImageDraw.Draw(image)
                font = ImageFont.truetype(str(korean_font), 30)
                for col in range(columns):
                    for row in range(16):
                        token = 701 + col * 16 + row
                        draw.text((90 + col * 900, 160 + row * 95), template.format(token),
                                  font=font, fill=0)
                        expected.append(token)
                doc = canvas.Canvas(str(path), pagesize=(600, 800))
                doc.drawImage(ImageReader(image), 0, 0, width=600, height=800)
                doc.save()
            output.append(Fixture(f"korean_{columns}col", path, tuple(expected), "korean", template, "kor+eng"))
    return output


def holdout_fixtures(directory, korean_font=None):
    """Different text/fonts/sizes, with real commas and genuine Latin acronyms.

    Kept separate from the 25 regression fixtures; never used by recognition.
    """
    from PIL import Image, ImageDraw, ImageFont
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    english = ("Inspect every letter, then read the next sentence.",
        "Keep this comma, please.", "The total is 1,250.75 dollars.",
        "A dog, a cat, and a bird.", "The thin tine lies beside the line.",
        "NASA uses CPU and GPU hardware.", "Version 2.4 is ready.",
        "Letters, words, and numbers stay in order.")
    korean = ("도서관에서 새로운 자료를 읽습니다.", "빠른 검색과 정확한 분석이 중요합니다.",
        "CPU 사용량과 API 응답을 확인합니다.", "오늘의 기온은 23.5도입니다.",
        "첫째, 원문을 보존하고 순서를 점검합니다.", "한글과 English 문장을 함께 읽습니다.",
        "서울에서 부산으로 이동합니다.", "문장부호, 숫자, 약어를 유지합니다.")
    output = []
    for name, font, columns, lowres, bodies in (
        ("english_small", _font(25), 1, True, english),
        ("english_clear", _font(32), 2, False, english),
        *(([("korean_small", ImageFont.truetype(str(korean_font), 28), 1, False, korean),
            ("korean_wide", ImageFont.truetype(str(korean_font), 36), 2, False, korean)]
            if korean_font and korean_font.is_file() else []))):
        path = directory / ("holdout_" + name + ".pdf")
        sentences = []
        with Image.new("L", (1800, 2400), 255) as image:
            draw = ImageDraw.Draw(image)
            for col in range(columns):
                for row, body in enumerate(bodies):
                    sentence = f"Item {801 + col * len(bodies) + row}. {body}"
                    sentences.append(sentence)
                    available = 1800 / columns - 140
                    fitted = font.font_variant(size=max(12, int(font.size * min(1, available / font.getlength(sentence)))))
                    draw.text((70 + col * 900, 160 + row * 110), sentence, font=fitted, fill=0)
            rendered = image.resize((600, 800), Image.Resampling.LANCZOS) if lowres else image
            doc = canvas.Canvas(str(path), pagesize=(600, 800))
            doc.drawImage(ImageReader(rendered), 0, 0, width=600, height=800)
            doc.save()
            if rendered is not image:
                rendered.close()
        output.append(Fixture("holdout_" + name, path, tuple(range(801, 801 + len(sentences))),
            "holdout", languages="kor+eng" if name.startswith("korean") else "eng",
            sentences=tuple(sentences)))
    return output


def order_cases():
    """Independent randomized geometry variations, no OCR noise in this tier."""
    from sailing_pdf import Box
    from sailing_pdf._human_order import Element
    cases = []
    for seed in range(80):
        rng = random.Random(seed)
        columns = 2 + seed % 2
        entries = [Element(0, Box(20, 10, 700, 45), "A spanning title")]
        expected = [0]
        for col in range(columns):
            for row in range(6):
                key = 1 + col * 6 + row
                x = 25 + col * 680 / columns + rng.uniform(-5, 5)
                y = 90 + row * 65 + rng.uniform(-3, 3)
                width = 680 / columns - 25 + rng.uniform(-12, 25)
                entries.append(Element(key, Box(x, y, x + width, y + rng.uniform(20, 38)),
                                       f"Item {key}"))
                expected.append(key)
        rng.shuffle(entries)
        cases.append((f"jitter_{seed:02d}", entries, expected, {}))
    entries = []
    panels = []
    for panel, (x, y) in enumerate(((20, 50), (380, 50), (20, 420), (380, 420))):
        panels.append(Box(x, y, x + 300, y + 300))
        for row in range(3):
            key = panel * 3 + row
            entries.append(Element(key, Box(x + 20, y + 30 + row * 70, x + 260, y + 60 + row * 70),
                                   f"Item {key}"))
    cases.append(("panel_zone_priority", entries[::-1], list(range(12)),
                  {"horizontal": (380,), "containers": tuple(panels)}))
    return cases


def metrics(expected, predicted):
    from collections import Counter
    wanted, counts = set(expected), Counter(predicted)
    retained = [value for value in predicted if value in wanted]
    first = {value: retained.index(value) for value in set(retained)}
    correct = total = 0
    for i, a in enumerate(expected):
        for b in expected[i + 1:]:
            total += 1
            correct += int(a in first and b in first and first[a] < first[b])
    return {"expected_items": len(expected), "recognized_items": len(first),
        "recall": len(first) / len(expected), "duplicates": sum(max(0, n - 1) for n in counts.values()),
        "unexpected": sum(value not in wanted for value in predicted),
        "pairwise_complete": correct / total if total else 1.0,
        "exact_order": list(predicted) == list(expected)}


def _cer_with_spaces(expected, actual):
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
        tessdata_dir=str(args.tessdata_dir) if args.tessdata_dir else None, ocr_languages=args.languages,
        ocr_refine=not args.no_refine)
    started = time.perf_counter()
    result = sailing_pdf.extract(args.input, settings=settings, tables=False)
    elapsed = time.perf_counter() - started
    print(json.dumps({"seconds": elapsed,
        "text": result.text,
        "predicted": [int(value) for value in re.findall(r"Item\s+(\d{3})[.,]", result.text)],
        "warnings": sorted({w for p in result.pages for w in p.diagnostics.warnings}),
        "strategy": [p.diagnostics.reading_order_strategy for p in result.pages]}))


def run(args, directory):
    import psutil
    from sailing_pdf._human_order import order_elements
    from benchmarks.resilience import _cer
    geometry = []
    for name, entries, expected, hints in order_cases():
        started = time.perf_counter()
        ordered = order_elements(entries, 720, 800, **hints)
        geometry.append({"name": name, **metrics(expected, ordered.keys),
                         "milliseconds": (time.perf_counter() - started) * 1000})
    pages = []
    inputs = fixtures(directory, args.korean_font)
    if args.holdout:
        inputs.extend(holdout_fixtures(directory, args.korean_font))
    for fixture in inputs:
        measurements = []
        for _ in range(args.repeats):
            command = [sys.executable, str(Path(__file__).resolve()), "--input", str(fixture.path),
                       "--tesseract", args.tesseract, "--languages", fixture.languages]
            if args.tessdata_dir:
                command.extend(["--tessdata-dir", str(args.tessdata_dir)])
            if args.no_refine:
                command.append("--no-refine")
            process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            monitor, peak = psutil.Process(process.pid), 0
            deadline = time.monotonic() + 60
            # Drain pipes while sampling. A dense page's JSON exceeds the small
            # Windows pipe buffer and would otherwise block the timed child.
            with ThreadPoolExecutor(max_workers=1) as collector:
                response = collector.submit(process.communicate)
                while process.poll() is None:
                    if time.monotonic() > deadline:
                        process.kill()
                        raise TimeoutError("audit_case_timeout")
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
                stdout, stderr = response.result()
            if process.returncode:
                raise RuntimeError(stderr.decode("utf-8", errors="replace"))
            measurements.append({**json.loads(stdout), "peak_tree_rss_mib": peak / 2**20})
        last = measurements[-1]
        sentences = fixture.sentences or tuple(fixture.template.format(token) for token in fixture.expected)
        normalize = lambda text: re.sub(r"\s+", "", text).casefold()
        actual = normalize(last["text"])
        intact = sum(normalize(sentence) in actual for sentence in sentences)
        first_item = re.search(r"Item\s+\d{3}[.,]", last["text"], re.IGNORECASE)
        body = last["text"][first_item.start():] if first_item else last["text"]
        expected_body = "\n".join(sentences)
        collapse = lambda text: " ".join(text.split())
        run_matches = []
        for measurement in measurements:
            first = re.search(r"Item\s+\d{3}[.,]", measurement["text"], re.IGNORECASE)
            recognized_body = measurement["text"][first.start():] if first else measurement["text"]
            run_matches.append(collapse(recognized_body) == collapse(expected_body))
        cer = 0.0 if normalize(body) == normalize(expected_body) else _cer(expected_body, body)
        pages.append({"name": fixture.name, "category": fixture.category,
            **metrics(fixture.expected, last["predicted"]),
            "predicted": last["predicted"], "warnings": last["warnings"], "strategy": last["strategy"],
            "intact_sentences": intact, "sentence_recall": intact / len(fixture.expected),
            "cer_ignore_whitespace_case": cer,
            "body_exact_with_word_spaces": collapse(body) == collapse(expected_body),
            "cer_keep_word_spaces_case": 0.0 if collapse(body) == collapse(expected_body) else
                _cer_with_spaces(collapse(expected_body), collapse(body)),
            "all_runs_exact_with_word_spaces": all(run_matches),
            "recognition_stable": all(m["text"] == last["text"] for m in measurements),
            "runs_seconds": [m["seconds"] for m in measurements],
            "median_seconds": statistics.median(m["seconds"] for m in measurements),
            "max_tree_rss_mib": max(m["peak_tree_rss_mib"] for m in measurements)})
    source_hashes = {name: hashlib.sha256((ROOT / "sailing_pdf" / name).read_bytes()).hexdigest()
                     for name in ("_human_order.py", "_ocr.py", "_ocr_geometry.py", "_ocr_refine.py", "_ocr_regions.py", "_ocr_tables.py",
                                  "_native.c", "_native_geometry.py", "paper_columnfix.py", "_reading_order.py",
                                  "tables.py", "extraction.py", "document.py", "_ocr_runtime.py", "_tesseract.py")}
    from sailing_pdf._ocr_runtime import command, TESSDATA
    from sailing_pdf import Settings
    prefix = command(Settings(tesseract_command=args.tesseract))
    version = subprocess.run([*prefix, "--version"], capture_output=True, timeout=20,
        check=True, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0).stdout.decode().splitlines()[0]
    models = {}
    for language in ("eng", "kor"):
        path = (args.tessdata_dir or TESSDATA) / (language + ".traineddata")
        if path.is_file():
            models[language] = hashlib.sha256(path.read_bytes()).hexdigest()
    report = {"python": platform.python_version(), "platform": platform.system(),
        "cpu": platform.processor(), "logical_cpus": os.cpu_count(),
        "tesseract": version, "model_sha256": models,
        "repeats": args.repeats, "refinement_enabled": not args.no_refine,
        "source_sha256": source_hashes,
        "method": "Generated, fixed-ground-truth fixtures; cold subprocess per timing; imports excluded; "
                  "10ms aggregate RSS sampling. Missing items count as wrong pairwise order. "
                  "Sentence recall requires complete original payloads including punctuation. "
                  "CER ignores whitespace/case and excludes the leading document header. "
                  "No claim about general document accuracy.",
        "geometry": geometry, "pdf": pages,
        "summary": {"geometry_exact": sum(r["exact_order"] for r in geometry),
                    "geometry_total": len(geometry), "pdf_exact": sum(r["exact_order"] for r in pages),
                    "body_exact_with_word_spaces": sum(r["body_exact_with_word_spaces"] for r in pages),
                    "all_runs_exact_with_word_spaces": sum(r["all_runs_exact_with_word_spaces"] for r in pages),
                    "pdf_total": len(pages)}}
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"summary": report["summary"], "pdf": [
        {k: r[k] for k in ("name", "recall", "pairwise_complete", "exact_order", "sentence_recall", "median_seconds")}
        for r in pages]}, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "docs" / "self-audit.json")
    parser.add_argument("--keep", type=Path)
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--holdout", action="store_true", help="Include independent text/font/size controls")
    parser.add_argument("--no-refine", action="store_true", help="Measure the same input with refinement disabled")
    parser.add_argument("--input", help=argparse.SUPPRESS)
    parser.add_argument("--languages", default="eng", help=argparse.SUPPRESS)
    parser.add_argument("--tessdata-dir", type=Path, help="Override the packaged language data")
    parser.add_argument("--korean-font", type=Path, default=Path("C:/Windows/Fonts/malgun.ttf")
                        if os.name == "nt" else Path("/usr/share/fonts/truetype/nanum/NanumGothic.ttf"))
    parser.add_argument("--tesseract", default="auto")
    args = parser.parse_args()
    if args.input:
        _child(args)
    elif args.keep:
        args.keep.mkdir(parents=True, exist_ok=True)
        run(args, args.keep)
    else:
        with tempfile.TemporaryDirectory(prefix="sailing-audit-") as directory:
            run(args, Path(directory))


if __name__ == "__main__":
    main()
