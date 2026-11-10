# SPDX-License-Identifier: Apache-2.0
"""Capture one unchanged official form page for bounded anchor replay."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def evaluate(page_number):
    import psutil
    import sailing_pdf
    from sailing_pdf import _human_order as human, _process

    _process.child_limits(512, 10)
    process = psutil.Process()
    process.cpu_affinity([process.cpu_affinity()[0]])
    source = next(
        s
        for s in json.loads((ROOT / "docs/web-real-forms-corpus.json").read_text())["sources"]
        if s["id"] == "irs-1040-2025"
    )
    path = ROOT / ".venv/web-real-corpus" / source["filename"]
    assert hashlib.sha256(path.read_bytes()).hexdigest() == source["sha256"]
    calls, busy = [], False
    original = human.order_elements

    def capture(elements, width, height, **kwargs):
        nonlocal busy
        entries = list(elements)
        if busy:
            return original(entries, width, height, **kwargs)
        if len(calls) >= 8:
            raise AssertionError("selected anchor capture exceeded")
        busy = True
        try:
            result = original(entries, width, height, **kwargs)
        finally:
            busy = False
        calls.append(
            dict(
                entries=[
                    dict(key=e.key, box=list(e.bbox.__dict__.values()), text=e.text, kind=e.kind)
                    for e in entries
                ],
                width=width,
                height=height,
                kwargs={
                    key: [list(b.__dict__.values()) if hasattr(b, "x0") else b for b in value]
                    for key, value in kwargs.items()
                },
                keys=result.keys,
                paths=result.paths,
                warnings=result.warnings,
            )
        )
        return result

    def forbidden(*args, **kwargs):
        raise AssertionError("native anchor capture started OCR")

    _process.run_bounded = forbidden
    human.order_elements = capture
    try:
        with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
            document[page_number - 1].extract()
    finally:
        human.order_elements = original
    for call in calls:
        entries = [
            human.Element(e["key"], human.Box(*e["box"]), e["text"], e["kind"])
            for e in call["entries"]
        ]
        call["anchors"] = list(human._anchor_numbers(entries).items())
    return dict(
        source=source["id"],
        page=page_number,
        input_sha256=source["sha256"],
        calls=calls,
        original_page_executions=1,
        postcapture_anchor_queries=len(calls),
        actual_ocr_invocations=0,
        before_runtime_source=(ROOT / "sailing_pdf/_human_order.py").read_text(),
        before_runtime_sha256=hashlib.sha256(
            (ROOT / "sailing_pdf/_human_order.py").read_bytes()
        ).hexdigest(),
    )


if __name__ == "__main__":
    page_number = 1 if "--page1" in sys.argv else 2
    if "--child" in sys.argv:
        sys.stdin.buffer.read()
        print(json.dumps(evaluate(page_number)), flush=True)
    else:
        from sailing_pdf._process import run_bounded

        status, data = run_bounded(
            [
                sys.executable,
                str(Path(__file__).resolve()),
                "--child",
                *(["--page1"] if page_number == 1 else []),
            ],
            b"",
            timeout=15,
            memory_mb=512,
            max_bytes=1000000,
            env=dict(os.environ, OMP_THREAD_LIMIT="1", OMP_NUM_THREADS="1"),
        )
        assert status == 0, (status, data[:1000])
        result = json.loads(data)
        target = ROOT / "docs/web-real-anchor-input.json"
        assert not target.exists()
        target.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print(
            json.dumps(
                dict(
                    page=page_number,
                    calls=len(result["calls"]),
                    elements=[len(c["entries"]) for c in result["calls"]],
                    anchors=[len(c["anchors"]) for c in result["calls"]],
                )
            )
        )
