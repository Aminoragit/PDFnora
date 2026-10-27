# SPDX-License-Identifier: Apache-2.0
"""Compare OCR inputs on known failures without feeding labels to recognition.

The ground truth is used only after recognition to score the experiment. No
correction dictionary or fixture-specific text replacement is permitted.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    from PIL import Image
    import sailing_pdf
    from sailing_pdf import _ocr
    from sailing_pdf._process import run_bounded
    from benchmarks.resilience import _cer
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=ROOT / ".venv" / "audit")
    parser.add_argument("--output", type=Path, default=ROOT / "docs" / "ocr-accuracy-experiments.json")
    parser.add_argument("--tesseract", default="C:/Program Files/Tesseract-OCR/tesseract.exe"
                        if os.name == "nt" else "tesseract")
    args = parser.parse_args()
    rows = []
    for case in ("korean_1col", "korean_2col", "lowres_3col"):
        korean = case.startswith("korean")
        ids = range(701, 717 if case.endswith("1col") else 733) if korean else range(101, 149)
        template = "Item {}. 문서의 순서와 내용을 확인합니다." if korean else "Item {}. Read this line in order."
        expected = "\n".join(template.format(i) for i in ids)
        native_dpi = 216 if korean else 72
        with sailing_pdf.open(args.input_dir / (case + ".pdf")) as document:
            with document[0].get_pixmap(dpi=native_dpi) as pixmap:
                original = pixmap.to_pil().convert("L")
            settings = sailing_pdf.Settings()
            for model in ("tessdata", "tessdata-best"):
                data_dir = ROOT / ".venv" / model
                if not (data_dir / "eng.traineddata").is_file():
                    continue
                dpis = (144, 192, 216, 288, 300) if korean else (144, 216, 288, 300)
                for dpi in dpis:
                    scale = dpi / native_dpi
                    with original.resize((round(original.width * scale), round(original.height * scale)),
                                         Image.Resampling.BICUBIC) as image:
                        with io.BytesIO() as buffer:
                            image.save(buffer, format="PNG", compress_level=1)
                            pixels = buffer.getvalue()
                        psm = 6 if korean else 3
                        command = [args.tesseract, "stdin", "stdout", "-l", "kor+eng" if korean else "eng",
                            "--tessdata-dir", str(data_dir), "--oem", "1", "--psm", str(psm), "--dpi", str(dpi),
                            "-c", "tessedit_create_tsv=1"]
                        started = time.perf_counter()
                        code, output = run_bounded(command, pixels, timeout=30, max_bytes=2_000_000,
                            env=dict(os.environ, OMP_THREAD_LIMIT="1", OMP_NUM_THREADS="1"))
                        lines, confidence = _ocr._parse_tsv(output, image.size, (600, 800), settings)
                    from sailing_pdf._human_order import Element, order_elements
                    order = order_elements([Element(i, line.bbox, line.text) for i, line in enumerate(lines)],
                                           600, 800)
                    text = "\n".join(lines[i].text for i in order.keys)
                    first = re.search(r"Item\s+\d{3}[.,]", text)
                    body = text[first.start():] if first else text
                    elapsed = time.perf_counter() - started
                    error = _cer(expected, body)
                    result = {"case": case, "model": model, "dpi": dpi, "psm": psm, "code": code,
                              "cer": error, "confidence": confidence,
                              "seconds": elapsed, "recognized": text}
                    rows.append(result)
                    print(json.dumps({k: v for k, v in result.items() if k != "recognized"}), flush=True)
            original.close()
    args.output.write_text(json.dumps({"method": "Labels used only for post-recognition scoring; "
        "CER ignores whitespace/case, counts punctuation; no word replacement.", "cases": rows},
        ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
