# SPDX-License-Identifier: Apache-2.0
"""One pinned scan, explicitly selected external OCR, with a bounded process tree."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def evaluate():
    import psutil
    from PIL import Image
    import sailing_pdf
    from sailing_pdf import _ocr, _ocr_runtime
    from sailing_pdf._process import child_limits, run_bounded

    child_limits(512, 20)
    process = psutil.Process()
    process.cpu_affinity([process.cpu_affinity()[0]])
    path = ROOT / ".venv/web-real-corpus/nist-handbook.pdf"
    expected = "2274bff0b4707f762948f5277eeb2bc2c008f60d66421dd38209bdd1e72fbf41"
    assert digest(path) == expected
    prefix = _ocr_runtime.external_command()
    assert prefix and len(prefix) == 1
    version_code, version = run_bounded([*prefix, "--version"], b"", timeout=5, max_bytes=4096)
    assert version_code == 0
    run, calls = _ocr.run_bounded, []

    def recognize(command, payload, **kwargs):
        assert not calls and command[0] == prefix[0]
        with Image.open(io.BytesIO(payload)) as image:
            assert image.n_frames == 1
            pixels = digest_bytes(image.tobytes())
            size = image.size
        started = time.perf_counter()
        code, data = run(command, payload, **kwargs)
        calls.append(dict(command=command, code=code, frames=1, size=size,
                          pixel_sha256=pixels, tsv=data.decode("utf-8-sig"),
                          seconds=time.perf_counter() - started))
        return code, data

    _ocr.run_bounded = recognize
    started = time.perf_counter()
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(
        ocr="force", ocr_languages="eng", ocr_refine=False,
        tesseract_command=prefix[0], ocr_timeout=10,
    )) as document:
        result = document[40].extract()
    assert len(calls) == 1 and calls[0]["code"] == 0
    assert "journals" in result.text and "ocr_applied" in result.diagnostics.warnings
    assert "ocr_runtime_fallback" not in result.diagnostics.warnings
    return dict(method=__doc__, source=path.name, source_sha256=expected, page=41,
                platform=sys.platform, python=sys.version, cpu_affinity_count=1,
                parent_and_descendants_memory_limit_mb=512, outer_timeout=20,
                executable=prefix[0], executable_sha256=digest(prefix[0]),
                version=version.decode("utf-8", errors="replace"),
                models={"eng": digest(_ocr_runtime.TESSDATA / "eng.traineddata")},
                engine=sailing_pdf.engine_info(), seconds=time.perf_counter() - started,
                result=result.to_dict(), calls=calls, actual_ocr_calls=1, actual_ocr_frames=1,
                explicit_external_success_is_native_success=False,
                whole_page_accuracy_proven=False)


def digest_bytes(value):
    return hashlib.sha256(value).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.child:
        print(json.dumps(evaluate(), ensure_ascii=True))
        return
    from sailing_pdf._process import run_bounded

    print(json.dumps(dict(cases=1, page=41, mode="force", language="eng", refine=False,
                          runtime="explicit existing external", frames=1, cpu_affinity=1,
                          memory_mb=512, timeout=20, expected_seconds=5)), flush=True)
    code, output = run_bounded(
        [sys.executable, str(Path(__file__).resolve()), "--child", "--output", str(args.output)],
        b"", timeout=20, max_bytes=1_000_000, memory_mb=512,
    )
    assert code == 0, f"runtime_selection_probe_failed:{code}"
    evidence = json.loads(output)
    evidence["runtime_source_sha256"] = {
        str(p.relative_to(ROOT)).replace("\\", "/"): digest(p)
        for p in (ROOT / "sailing_pdf").glob("*") if p.suffix in (".py", ".c", ".pyd")
    }
    evidence["probe_source_sha256"] = digest(Path(__file__))
    args.output.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(dict(actual_ocr_calls=1, frames=1, seconds=evidence["seconds"],
                          warnings=evidence["result"]["diagnostics"]["warnings"])), flush=True)


if __name__ == "__main__":
    main()
