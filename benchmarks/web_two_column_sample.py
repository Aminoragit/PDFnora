# SPDX-License-Identifier: Apache-2.0
"""One unchanged official two-column math/code page, without OCR."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def evaluate():
    import time
    import psutil
    import sailing_pdf
    from sailing_pdf import _ocr, _process

    _process.child_limits(512, 15)
    process = psutil.Process()
    process.cpu_affinity([process.cpu_affinity()[0]])
    source = json.loads((ROOT / "docs/web-real-two-column-corpus.json").read_text())[
        "sources"
    ][0]
    path = ROOT / ".venv/web-real-corpus" / source["filename"]
    assert hashlib.sha256(path.read_bytes()).hexdigest() == source["sha256"]

    def forbidden(*args, **kwargs):
        raise AssertionError("native sample started OCR")

    _ocr.run_bounded = _process.run_bounded = forbidden
    started = time.perf_counter()
    ocr_mode = "auto" if "--auto" in sys.argv else "off"
    with sailing_pdf.open(
        path, settings=sailing_pdf.Settings(ocr=ocr_mode, ocr_languages="eng")
    ) as document:
        page = document[2]
        result = page.extract()
        words = page.get_text("words")
        glyphs, chars = page._memo["prepared"]
        data = dict(
            source=source["id"],
            page=3,
            ocr_mode=ocr_mode,
            input_sha256=source["sha256"],
            text=result.text,
            markdown=result.markdown,
            words=words,
            raw_chars=chars,
            glyphs=[
                (g.index, g.char, g.x0, g.y0, g.x1, g.y1, g.upright) for g in glyphs
            ],
            blocks=[
                dict(
                    type=b.type,
                    text=b.content,
                    rect=b.rect.__dict__,
                    markdown=b.markdown,
                    path=b.reading_zone_path,
                    lines=[
                        dict(
                            text=line.text,
                            rect=line.bbox.__dict__,
                            groups=[[g.index for g in group] for group in line._groups],
                            word_texts=line._word_texts,
                        )
                        for line in page._memo.get("text_block_lines", {}).get(
                            (b.content, b.rect), ()
                        )
                    ],
                )
                for b in result.blocks
            ],
            warnings=list(result.diagnostics.warnings),
            font_mapping_work=page._memo.get("native_font_mapping_work"),
            inline_script_work=page._memo.get("native_inline_script_work"),
            math_overlay_work=page._memo.get("native_math_overlay_work"),
            math_structure_work=page._memo.get("native_math_structure_work"),
        )
    data.update(
        seconds=time.perf_counter() - started,
        cpu_affinity_count=1,
        memory_limit_mb=512,
        timeout_seconds=20,
        actual_ocr_invocations=0,
        runtime_sha256={
            str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (
                ROOT / "sailing_pdf/_human_order.py",
                ROOT / "sailing_pdf/paper_columnfix.py",
                ROOT / "sailing_pdf/_reading_order.py",
                ROOT / "sailing_pdf/_native_math_encoding.py",
                ROOT / "sailing_pdf/_native_math_shapes.py",
                ROOT / "sailing_pdf/_native_mapping.py",
                ROOT / "sailing_pdf/_native_inline_scripts.py",
                ROOT / "sailing_pdf/_native_math_overlays.py",
                ROOT / "sailing_pdf/_native_math_structure.py",
                ROOT / "sailing_pdf/_native_visibility.py",
                ROOT / "sailing_pdf/extraction.py",
            )
        },
    )
    return data


if __name__ == "__main__":
    if "--child" in sys.argv:
        sys.stdin.buffer.read()
        print(json.dumps(evaluate()), flush=True)
    else:
        from sailing_pdf._process import run_bounded

        code, output = run_bounded(
            [
                sys.executable,
                str(Path(__file__).resolve()),
                "--child",
                *(["--auto"] if "--auto" in sys.argv else []),
            ],
            b"",
            timeout=20,
            max_bytes=2000000,
            memory_mb=512,
            env=dict(os.environ, OMP_THREAD_LIMIT="1", OMP_NUM_THREADS="1"),
        )
        assert code == 0, (code, output[:1000])
        result = json.loads(output)
        stage = (
            "structure-final"
            if "--structure-final" in sys.argv
            else "structure"
            if "--structure" in sys.argv
            else "negation"
            if "--negation" in sys.argv
            else "primes"
            if "--primes" in sys.argv
            else "inline-breaks"
            if "--inline-breaks" in sys.argv
            else "inline-scripts"
            if "--inline-scripts" in sys.argv
            else "math-shape"
            if "--math-shape" in sys.argv
            else "math"
            if "--math" in sys.argv
            else "after"
            if "--after" in sys.argv
            else "before"
        )
        target = ROOT / f"docs/web-real-two-column-{stage}.json"
        assert not target.exists()
        target.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print(
            json.dumps(
                {k: result[k] for k in ("source", "page", "seconds", "warnings")}
            )
        )
        print(
            json.dumps(
                dict(
                    words=len(result["words"]),
                    glyphs=len(result["glyphs"]),
                    blocks=len(result["blocks"]),
                )
            )
        )
