# SPDX-License-Identifier: Apache-2.0
"""Measure real public PDFs and render crops/path overlays from actual results.

python tools/real_document_examples.py --download --tessdata-dir .venv/tessdata

Only this authoring tool downloads the fixed public sources on explicit request.
It checks their hashes before parsing. The library never downloads OCR models.
Each timed run uses a fresh process and includes PDF opening and extraction;
imports, downloads, hashing and README image rendering are excluded. OCR's own
rendering, Tesseract startup/refinement and reading order remain inside timing.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import platform
import re
import statistics
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
MANIFEST = ROOT / "docs" / "real-document-cases.json"


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def child(args, manifest):
    import sailing_pdf
    if args.child.startswith("whole-"):
        source_id = args.child.removeprefix("whole-")
        case = {"ocr": "auto", "languages": "kor+eng" if source_id == "krihs" else "eng"}
    else:
        case = next(c for c in manifest["cases"] if c["id"] == args.child)
        source_id = case["source"]
    settings = sailing_pdf.Settings(ocr=case["ocr"], ocr_languages=case["languages"],
        tessdata_dir=str(args.tessdata_dir.resolve()) if args.tessdata_dir else None,
        tesseract_command=args.tesseract)
    started = time.perf_counter()
    with sailing_pdf.open(args.cache / manifest["sources"][source_id]["filename"], settings=settings) as doc:
        total = len(doc)
        pages = [doc[case["page"] - 1].extract()] if "page" in case else [p.extract() for p in doc]
    seconds = time.perf_counter() - started
    print(json.dumps({"seconds": seconds, "source_pages": total, "pages_processed": len(pages),
        "output_chars": sum(len(p.text) for p in pages),
        "tables": sum(b.type == "table" for p in pages for b in p.blocks),
        "output_sha256": hashlib.sha256("\n\n".join(p.markdown for p in pages).encode("utf-8")).hexdigest(),
        "warnings": sorted({w for p in pages for w in p.diagnostics.warnings}),
        "result": pages[0].to_dict() if "page" in case else None}, ensure_ascii=False))


def bounds(blocks):
    return [min(b["rect"]["x0"] for b in blocks), min(b["rect"]["y0"] for b in blocks),
            max(b["rect"]["x1"] for b in blocks), max(b["rect"]["y1"] for b in blocks)]


def selected(page, crop):
    return [(i + 1, b) for i, b in enumerate(page["blocks"]) if b["rect"] and
        crop[0] <= b["rect"]["x0"] and b["rect"]["x1"] <= crop[2] and
        crop[1] <= b["rect"]["y0"] and b["rect"]["y1"] <= crop[3]]


def issue_checks(examples, manifest):
    cases = {e["id"]: e["page_result"] for e in examples}
    open_tables = [b for b in cases["korean-table"]["blocks"] if b["type"] == "table"
                   and b["rect"]["x0"] < 60 and 150 < b["rect"]["y0"] < 525]
    matches = sum(b["rows"] == expected for b, expected in zip(
        open_tables, manifest["checks"]["korean_open_table_rows"]))
    ocr = cases["korean-thr"]["blocks"]
    text = "\n\n".join(b["content"] for b in ocr)
    next_heading = next((i for i, b in enumerate(ocr) if b["content"].startswith("12.")), -1)
    grid = [(i, b) for i, b in enumerate(ocr) if b["type"] == "table"
            and b["rect"]["x0"] > 400 and 140 < b["rect"]["y0"] < 165]
    form = "\n\n".join(b["content"] for b in cases["w9-form"]["blocks"])
    note, label = form.find("Number To Give the Requester"), form.find("Social security number")
    return {"open_tables_exact": matches, "open_tables_total": 5,
        "all_30_outer_cells_recovered": len(open_tables) == matches == 5,
        "numeric_separator_restored": "2,338" in text,
        "first_parenthesized_english_restored": any("등록된" in b["content"] and
            "(Random Sampling)" in b["content"] for b in ocr),
        "ocr_table_atomic_before_following_heading": len(grid) == 1 and grid[0][0] < next_heading
            and "65 미만" in grid[0][1]["content"] and "175 이상" in grid[0][1]["content"]
            and grid[0][1]["source"] == "ocr",
        "form_tin_prose_precedes_field_labels": 0 <= note < label}


def residual_checks(examples, manifest):
    cases = {e['id']: e['page_result'] for e in examples}
    tables = [b for b in cases['korean-thr']['blocks'] if b['type'] == 'table']
    text = ' '.join(' '.join(b['content'] for b in cases['archive-scan']['blocks']).split())
    start, end = text.find('The opening section'), text.find('In many ways')
    reference = manifest['checks']['archive_opening_section']
    return {'korean_ocr_table_exact': len(tables) == 1 and tables[0]['rows'] == manifest['checks']['korean_ocr_table_rows'],
        'korean_ocr_header_span': len(tables) == 1 and any(
            c['row'] == 0 and c['column'] == 0 and c['column_span'] == 2 for c in tables[0]['cells']),
        'typewriter_opening_section_exact': 0 <= start < end and text[start:end].strip() == reference,
        'typewriter_forces_restored': 'forces at work' in text and 'torces' not in text,
        'typewriter_equation_restored': 'elements in the equation: some highly' in text and 'equatio:' not in text}


def path_groups(page, case):
    """Coalesce consecutive output blocks for legible labels; never reorder them."""
    groups = []
    for number, block in selected(page, case["crop"]):
        if block["type"] == "image":
            continue
        path = block["reading_zone_path"] or ""
        if case["path_style"] == "headings":
            match = re.match(r"(.*?\.col:\d+)", path)
            split = page["diagnostics"]["split_x"]
            column = (match[1] if match else "native.col:" + str(int(
                (block["rect"]["x0"] + block["rect"]["x1"]) / 2 >= split))
                if split is not None else path)
            heading = re.match(r"^\D{0,4}\d{1,2}\.\s*[가-힣]", block["content"])
            new = (not groups or groups[-1]["group_key"] != column or bool(heading)
                   or block["type"] == "table" or groups[-1].get("ends_in_table"))
            key = column
        else:
            new = not groups or groups[-1]["group_key"] != path
            key = path
        if new:
            groups.append({"number": len(groups) + 1, "group_key": key, "members": []})
        groups[-1]["members"].append((number, block))
        groups[-1]["ends_in_table"] = block["type"] == "table"
    for group in groups:
        group["rect_points"] = bounds([b for _, b in group["members"]])
        group["output_indices"] = [n for n, _ in group["members"]]
        group["reading_orders"] = [b["reading_order"] for _, b in group["members"]]
        group["zone_paths"] = list(dict.fromkeys(b["reading_zone_path"] for _, b in group["members"]))
        group["text"] = "\n\n".join(b["content"] for _, b in group.pop("members"))
    return groups


def overlay(snippet, groups, crop, scale, font_path, strategy):
    from PIL import Image, ImageDraw, ImageFont
    top, bottom, margin = 100, 66, 60
    canvas = Image.new("RGB", (snippet.width + margin * 2, snippet.height + top + bottom), "#f2f5fa")
    with snippet.convert("RGB") as rgb:
        canvas.paste(rgb, (margin, top))
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.truetype(str(font_path), 32)
    small = ImageFont.truetype(str(font_path), 24)
    number_font = ImageFont.truetype(str(font_path), 28)
    title = "ACTUAL THR OUTPUT" if strategy == "thr-hierarchical-1" else "ACTUAL NATIVE OUTPUT"
    draw.text((24, 14), title + " / 실제 읽기 순서", font=font, fill="#18243a")
    draw.text((24, 57), "연속된 출력 블록만 묶어 표시 · 번호 순서로 읽기 · 원본 좌표 사용", font=small, fill="#47546b")
    colors = ("#1d4ed8", "#047857", "#9a3412", "#7e22ce")
    keys, nodes = {}, []
    for group in groups:
        rect = [(value - crop[i % 2]) * scale for i, value in enumerate(group["rect_points"])]
        x0, y0, x1, y1 = rect
        x0, x1 = x0 + margin, x1 + margin
        color = colors[keys.setdefault(group["group_key"], len(keys)) % len(colors)]
        draw.rounded_rectangle((x0 - 4, y0 + top - 5, x1 + 4, y1 + top + 5),
                               radius=7, outline=color, width=3)
        nodes.append((x0 - 35, top + y0 + min(17, (y1 - y0) / 2), color, group))

    def arrow(points, color):
        draw.line(points, fill="white", width=11, joint="curve")
        draw.line(points, fill=color, width=5, joint="curve")
        (ax, ay), (bx, by) = points[-2:]
        angle = math.atan2(by - ay, bx - ax)
        draw.polygon([(bx, by), (bx - 15 * math.cos(angle - .45), by - 15 * math.sin(angle - .45)),
                      (bx - 15 * math.cos(angle + .45), by - 15 * math.sin(angle + .45))], fill=color)

    for previous, current in zip(nodes, nodes[1:]):
        x0, y0, _, group = previous
        x1, y1, color, _ = current
        if abs(x1 - x0) < 80:
            points = [(x0, y0 + 23), (x1, y1 - 26)]
        elif y1 < y0:
            # Whitespace at the column boundary carries the return to the top.
            gutter = round(snippet.width / 2) + margin
            last_bottom = top + (group["rect_points"][3] - crop[1]) * scale + 18
            return_y = max(top + 8, y1 - 35)
            points = [(x0, y0 + 23), (x0, last_bottom), (gutter, last_bottom),
                      (gutter, return_y), (x1, return_y), (x1, y1 - 26)]
        else:
            points = [(x0, y0 + 23), (x0, y1 - 34), (x1, y1 - 34), (x1, y1 - 26)]
        arrow(points, color)
    for x, y, color, group in nodes:
        draw.ellipse((x - 23, y - 23, x + 23, y + 23), fill=color, outline="white", width=3)
        draw.text((x, y - 1), str(group["number"]), font=number_font, anchor="mm", fill="white")
    draw.text((24, canvas.height - 47), "Reading-order visualization, not measured eye tracking / 원본의 인식 오류는 결과에 유지",
              font=small, fill="#47546b")
    return canvas


def run(args, manifest):
    import sailing_pdf
    args.cache.mkdir(parents=True, exist_ok=True)
    args.output.mkdir(parents=True, exist_ok=True)
    for source in manifest["sources"].values():
        path = args.cache / source["filename"]
        if not path.exists() and args.download:
            request = urllib.request.Request(source["url"], headers={"User-Agent": "sailing_pdf-real-document-audit/0.4"})
            with urllib.request.urlopen(request, timeout=45) as response:
                data = response.read(40_000_001)
            if len(data) > 40_000_000 or not data.startswith(b"%PDF"):
                raise ValueError("invalid_source_download")
            if hashlib.sha256(data).hexdigest() != source["sha256"]:
                raise ValueError("source_hash_changed: " + source["filename"])
            path.write_bytes(data)
        if hashlib.sha256(path.read_bytes()).hexdigest() != source["sha256"]:
            raise ValueError("source_hash_changed: " + source["filename"])
    measurements, outputs = [], {}
    jobs = ["whole-" + key for key in manifest["sources"]] + [c["id"] for c in manifest["cases"]]
    if args.render_only:
        prior = load(args.output / "results.json")
        measurements = prior["measurements"]
        outputs = {e["id"]: e["page_result"] for e in prior["examples"]}
        jobs = []
    for job in jobs:
        runs = []
        for _ in range(args.repeats):
            command = [sys.executable, str(Path(__file__).resolve()), "--child", job,
                       "--cache", str(args.cache.resolve()), "--tesseract", args.tesseract]
            if args.tessdata_dir:
                command.extend(["--tessdata-dir", str(args.tessdata_dir.resolve())])
            process = subprocess.run(command, capture_output=True, timeout=180, check=True,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            value = json.loads(process.stdout)
            outputs[job] = value.pop("result")
            runs.append(value)
        seconds = statistics.median(r["seconds"] for r in runs)
        measurements.append({"id": job, "source_pages": runs[0]["source_pages"],
            "pages_processed": runs[0]["pages_processed"], "median_seconds": seconds,
            "recognition_stable": len({r["output_sha256"] for r in runs}) == 1,
            "mean_seconds_per_processed_page": seconds / runs[0]["pages_processed"], "runs": runs})
        print(job, runs[0]["pages_processed"], "pages", round(seconds, 4), "s", flush=True)
    examples = []
    for case in manifest["cases"]:
        page = outputs[case["id"]]
        source = manifest["sources"][case["source"]]
        crop = case["crop"]
        dpi, scale = 200, 200 / 72
        with sailing_pdf.open(args.cache / source["filename"], settings=sailing_pdf.Settings(ocr="off")) as doc:
            with doc[case["page"] - 1].get_pixmap(dpi=dpi) as pix:
                image = pix.to_pil()
                try:
                    with image.crop(tuple(round(v * scale) for v in crop)) as snippet:
                        snippet.save(args.output / (case["id"] + ".png"))
                        groups = path_groups(page, case) if "path_style" in case else []
                        if groups:
                            with overlay(snippet, groups, crop, scale, args.font,
                                         page["diagnostics"]["reading_order_strategy"]) as visual:
                                visual.save(args.output / (case["id"] + "-path.png"))
                finally:
                    image.close()
        blocks = [b for _, b in selected(page, crop)]
        examples.append({**case, "source_sha256": source["sha256"], "render_dpi": dpi,
            "displayed_markdown": "\n\n".join(b["markdown"] for b in blocks),
            "displayed_text": "\n\n".join(b["content"] for b in blocks), "path_groups": groups,
            "page_result": page})
    collapse = lambda value: " ".join(value.split())
    table_example = next(e for e in examples if e["id"] == "korean-table")
    tables = [b for _, b in selected(table_example["page_result"], table_example["crop"]) if b["type"] == "table"]
    korean = next(e for e in examples if e["id"] == "korean-native")
    archive = next(e for e in examples if e["id"] == "archive-scan")
    checks = {"korean_native_excerpt_exact": collapse(korean["displayed_text"]) == manifest["checks"]["korean_native_excerpt"],
        "korean_table_exact": len(tables) == 1 and tables[0]["rows"] == manifest["checks"]["korean_table_rows"],
        "korean_table_header_spans": [[c["row_span"], c["column_span"]] for c in tables[0]["cells"] if c["row"] == 0] if tables else [],
        "archive_excerpt_exact": collapse(archive["displayed_text"]) == manifest["checks"]["archive_excerpt"]}
    report = {"date": "2026-10-28", "version": sailing_pdf.__version__, "engine": sailing_pdf.engine_info(),
        "python": platform.python_version(), "platform": platform.platform(), "logical_cpus": os.cpu_count(),
        "repeats": args.repeats, "sources": manifest["sources"],
        "method": "Fresh process per run; imports/downloads/hashing/README PNG rendering excluded; PDF open, selected-page extraction, internal OCR rendering, Tesseract startup/refinement and reading order included. Full-file and one-page timings are separate. Paths coalesce only consecutive actual output blocks. No manual correction of recognized output. Full-document correctness is not asserted.",
        "tesseract": subprocess.run([args.tesseract, "--version"], capture_output=True, check=True,
            timeout=10, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0).stdout.decode().splitlines()[0],
        "model_sha256": {lang: hashlib.sha256((args.tessdata_dir / (lang + ".traineddata")).read_bytes()).hexdigest()
            for lang in ("eng", "kor") if args.tessdata_dir and (args.tessdata_dir / (lang + ".traineddata")).is_file()},
        "settings": {"ocr_threads": 1, "max_ocr_pixels": 8_000_000, "ocr_refine": True},
        "source_sha256": {n: hashlib.sha256((ROOT / "sailing_pdf" / n).read_bytes()).hexdigest()
            for n in ("_ocr.py", "_ocr_refine.py", "_ocr_regions.py", "_ocr_tables.py", "_human_order.py",
                      "tables.py", "document.py", "extraction.py")},
        "measurements": measurements, "manual_reference_checks": checks,
        "observed_issue_checks": issue_checks(examples, manifest),
        "residual_ocr_checks": residual_checks(examples, manifest), "examples": examples}
    before = args.output / "results-before-0.4.1.json"
    if before.exists():
        report["observed_issue_checks_before"] = issue_checks(load(before)["examples"], manifest)
    before = args.output / "results-before-0.4.2.json"
    if before.exists():
        report['residual_ocr_checks_before'] = residual_checks(load(before)['examples'], manifest)
    (args.output / "results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for example in examples:
        (args.output / (example["id"] + ".md")).write_text(
            "\n\n".join(
                b["markdown"] for b in example["page_result"]["blocks"] if b["markdown"]) + "\n",
            encoding="utf-8")
    print(json.dumps(checks, ensure_ascii=False), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--render-only", action="store_true", help="Reuse measured results; regenerate only visual assets")
    parser.add_argument("--cache", type=Path, default=ROOT / ".venv" / "real-docs")
    parser.add_argument("--output", type=Path, default=ROOT / "docs" / "assets" / "real")
    parser.add_argument("--repeats", type=int, default=3)
    windows_tesseract = Path("C:/Program Files/Tesseract-OCR/tesseract.exe")
    parser.add_argument("--tesseract", default=str(windows_tesseract)
                        if os.name == "nt" and windows_tesseract.is_file() else "tesseract")
    parser.add_argument("--tessdata-dir", type=Path)
    parser.add_argument("--font", type=Path, default=Path("C:/Windows/Fonts/malgun.ttf") if os.name == "nt"
                        else Path("/usr/share/fonts/truetype/nanum/NanumGothic.ttf"))
    parser.add_argument("--child", help=argparse.SUPPRESS)
    args = parser.parse_args()
    manifest = load(MANIFEST)
    if args.child:
        child(args, manifest)
    else:
        run(args, manifest)


if __name__ == "__main__":
    main()
