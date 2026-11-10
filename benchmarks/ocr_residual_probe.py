# SPDX-License-Identifier: Apache-2.0
"""One original KRIHS page: verify the historical parenthesized-English failure."""

from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    from PIL import Image
    import sailing_pdf
    from sailing_pdf import _ocr, _ocr_runtime

    assert sys.platform.startswith("linux")
    output = Path(sys.argv[1])
    print(json.dumps(dict(source="KRIHS", page=7, mode="force", languages="kor+eng",
                          refine=True, actual_pages=1, frame_allowance=32, batches_allowance=8,
                          ocr_timeout=10, cpu_affinity=1, container_memory_mb=512,
                          runtime="native tesserocr only", expected_seconds=5)), flush=True)
    affinity = os.sched_getaffinity(0)
    os.sched_setaffinity(0, {min(affinity)})
    source = ROOT / ".venv/real-docs/krihs-202505.pdf"
    assert digest(source) == "a38cec21fe94208e6653ae6d97b08582e51461432015a73fa3551107b7021eef"
    calls = []
    actual = _ocr.run_bounded
    total_frames = 0

    def recognize(command, payload, **kwargs):
        nonlocal total_frames
        assert command[:2] == [sys.executable, str(ROOT / "sailing_pdf/_tesseract.py")]
        geometry, hashes = [], []
        with Image.open(io.BytesIO(payload)) as image:
            for i in range(image.n_frames):
                image.seek(i)
                geometry.append(image.size)
                hashes.append(hashlib.sha256(image.tobytes()).hexdigest())
        assert len(calls) < 8 and total_frames + len(geometry) <= 32
        total_frames += len(geometry)
        started = time.perf_counter()
        code, data = actual(command, payload, **kwargs)
        calls.append(dict(command=command, code=code, frames=len(geometry), sizes=geometry,
                          pixel_sha256=hashes, tsv=data.decode("utf-8-sig"),
                          seconds=time.perf_counter() - started))
        output.with_suffix(".partial.json").write_text(json.dumps(dict(calls=calls), indent=2) + "\n", encoding="utf-8")
        return code, data

    _ocr.run_bounded = recognize
    started = time.perf_counter()
    with sailing_pdf.open(source, settings=sailing_pdf.Settings(
        ocr="force", ocr_languages="kor+eng", ocr_timeout=10,
    )) as document:
        page = document[6]
        result = page.extract()
        words = page.get_text("words")
        work = {k: v for k, v in page._memo.items() if k.endswith("_work")}
    prefix = "등록된 중개업소) 내 무작위 추출"
    first = next((b for b in result.blocks if prefix in b.content), None)
    expected = prefix + "(Random Sampling)"
    check = first is not None and first.content == expected
    assert calls and all(row["code"] == 0 for row in calls) and not _ocr_runtime._native_unavailable
    evidence = dict(method=__doc__, source=source.name, source_sha256=digest(source), page=7,
                    python=sys.version, platform=sys.platform, engine=sailing_pdf.engine_info(),
                    runtime="native tesserocr", cpu_affinity_count=1,
                    models={name: digest(_ocr_runtime.TESSDATA / (name + ".traineddata")) for name in ["eng", "kor"]},
                    seconds=time.perf_counter() - started, calls=calls, actual_ocr_calls=len(calls),
                    actual_ocr_frames=total_frames, result=result.to_dict(), words=words, work=work,
                    reference=expected, first_phrase_and_adjacent_native_reference_match=check,
                    other_sampling_occurrences=result.text.count("(Random Sampling)"),
                    whole_page_accuracy_proven=False, runtime_source_sha256={
                        str(p.relative_to(ROOT)).replace("\\", "/"): digest(p)
                        for p in (ROOT / "sailing_pdf").glob("*") if p.suffix in (".py", ".c")},
                    probe_source_sha256=digest(Path(__file__)))
    output.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(dict(first_phrase_correct=check, actual_ocr_calls=len(calls),
                          actual_ocr_frames=total_frames, seconds=evidence["seconds"],
                          warnings=result.diagnostics.warnings)), flush=True)


if __name__ == "__main__":
    main()
