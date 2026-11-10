# SPDX-License-Identifier: Apache-2.0
"""Probe one unchanged downloaded CJK page in a bounded single-CPU worker."""

from __future__ import annotations

import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def hashes():
    return {
        str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in (ROOT / "sailing_pdf").glob("*")
        if p.suffix in (".py", ".c", ".pyd")
    }


def evaluate(job):
    import psutil
    import sailing_pdf
    from sailing_pdf import _process

    _process.child_limits(512, 15)
    process = psutil.Process()
    process.cpu_affinity([process.cpu_affinity()[0]])
    path = ROOT / ".venv/web-real-corpus" / job["filename"]
    assert hashlib.sha256(path.read_bytes()).hexdigest() == job["sha256"]
    started = time.perf_counter()
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document[job["page"] - 1]
        result = page.extract()
        words = page.get_text("words")
        glyphs, chars = page._memo["prepared"]
        tables = page.find_tables()
        report = dict(
            page_count=len(document),
            text=result.text,
            words=words,
            blocks=[
                dict(type=b.type, text=b.content, box=[b.rect.x0, b.rect.y0, b.rect.x1, b.rect.y1])
                for b in result.blocks
            ],
            diagnostics=asdict(result.diagnostics),
            glyphs=len(glyphs),
            upright=sum(g.upright for g in glyphs),
            raw_slots=len(chars),
            table_shapes=[(len(t.rows), len(t.rows[0]) if t.rows else 0) for t in tables],
            tables=[t.rows for t in tables],
            first_glyphs=[
                (g.index, g.char, g.x0, g.y0, g.x1, g.y1, g.upright) for g in glyphs[:30]
            ],
            geometry=[(g.index, g.char, g.x0, g.y0, g.x1, g.y1, g.upright) for g in glyphs],
            raw_chars=chars,
        )
    return dict(
        report,
        source=job["source"],
        page=job["page"],
        input_sha256=job["sha256"],
        seconds=time.perf_counter() - started,
        source_sha256=hashes(),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True)
    parser.add_argument("--page", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.child:
        print(json.dumps(evaluate(json.loads(sys.stdin.buffer.read())), ensure_ascii=True))
        return
    from sailing_pdf._process import run_bounded

    path = ROOT / ".venv/web-real-corpus" / (args.source + ".pdf")
    job = dict(
        source=args.source,
        filename=path.name,
        page=args.page,
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
    )
    runtime = hashes()
    print(
        json.dumps(
            dict(
                source=args.source,
                pages=[args.page],
                page_executions=1,
                cpu_affinity=1,
                memory_mb=512,
                timeout_seconds=20,
                ocr="off",
            )
        ),
        flush=True,
    )
    code, data = run_bounded(
        [
            sys.executable,
            str(Path(__file__).resolve()),
            "--child",
            "--source",
            args.source,
            "--page",
            str(args.page),
            "--output",
            str(args.output),
        ],
        json.dumps(job).encode(),
        timeout=20,
        memory_mb=512,
        max_bytes=1500000,
    )
    if code:
        raise RuntimeError(f"cjk_probe_failed:{code}")
    result = json.loads(data)
    assert result["source_sha256"] == runtime == hashes()
    args.output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            dict(
                seconds=result["seconds"],
                glyphs=result["glyphs"],
                upright=result["upright"],
                diagnostics=result["diagnostics"],
                tables=result["table_shapes"],
                text_start=result["text"][:420],
            ),
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
