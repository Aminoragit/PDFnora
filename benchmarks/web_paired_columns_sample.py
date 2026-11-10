# SPDX-License-Identifier: Apache-2.0
"""Two chart counterexamples, paired-column inference off/on, no full corpus."""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
CASES = [("ipcc-synthesis", 38), ("nasa-geos", 8)]


def hashes():
    return {
        str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in (ROOT / "sailing_pdf").glob("*")
        if p.suffix in (".py", ".c", ".pyd")
    }


def digest(value):
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()


def evaluate(job):
    import psutil
    import sailing_pdf
    from sailing_pdf import _vertical_rule_tables, _process

    _process.child_limits(512, 15)
    p = psutil.Process()
    p.cpu_affinity([p.cpu_affinity()[0]])
    if not job["enabled"]:
        _vertical_rule_tables.cell_groups = lambda *_a, **_k: []
    path = ROOT / ".venv/web-real-corpus" / job["filename"]
    assert hashlib.sha256(path.read_bytes()).hexdigest() == job["sha256"]
    started = time.perf_counter()
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document[job["page"] - 1]
        result = page.extract()
        words = page.get_text("words")
        payload = "".join(
            b.content
            if b.type == "text"
            else "".join(c for row in b.rows for c in row)
            if b.type == "table"
            else ""
            for b in result.blocks
        )
        body = "".join("".join(w[4] for w in words).split())
        assert body == "".join(payload.split())
        tables = [
            dict(
                rows=t.rows,
                cells=[
                    (
                        c.row,
                        c.column,
                        c.row_span,
                        c.column_span,
                        c.text,
                        (c.bbox.x0, c.bbox.y0, c.bbox.x1, c.bbox.y1),
                    )
                    for c in t.cells
                ],
            )
            for t in page.find_tables()
        ]
        output = dict(
            enabled=job["enabled"],
            body_sha256=digest(body),
            character_counter=digest(sorted(Counter(body).items())),
            words_sha256=digest(words),
            tables_sha256=digest(tables),
            warnings=list(result.diagnostics.warnings),
            source_sha256=hashes(),
            seconds=time.perf_counter() - started,
        )
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--source", choices=["ipcc-synthesis", "nasa-geos", "irs-1040-2025"])
    args = parser.parse_args()
    if args.child:
        print(json.dumps(evaluate(json.loads(sys.stdin.buffer.read()))))
        return
    from sailing_pdf._process import run_bounded

    sources = {
        s["id"]: s
        for filename in ["web-real-corpus.json", "web-real-forms-corpus.json"]
        for s in json.loads((ROOT / "docs" / filename).read_text(encoding="utf-8"))["sources"]
    }
    selected = (
        [("irs-1040-2025", 1)]
        if args.source == "irs-1040-2025"
        else [
            (source, page) for source, page in CASES if args.source is None or source == args.source
        ]
    )
    reports = []
    runtime = hashes()
    print(
        json.dumps(
            dict(
                cases=selected,
                original_page_executions=len(selected) * 2,
                cpu_affinity=1,
                memory_mb=512,
                worker_timeout_seconds=20,
                ocr="off",
            )
        ),
        flush=True,
    )
    for source, page in selected:
        runs = []
        for enabled in [False, True]:
            job = dict(sources[source], page=page, enabled=enabled)
            code, data = run_bounded(
                [
                    sys.executable,
                    str(Path(__file__).resolve()),
                    "--child",
                    "--output",
                    str(args.output),
                ],
                json.dumps(job).encode(),
                timeout=20,
                memory_mb=512,
                max_bytes=100000,
            )
            if code:
                raise RuntimeError(f"paired_sample_failed:{source}:{page}:{code}")
            item = json.loads(data)
            assert item["source_sha256"] == runtime == hashes()
            runs.append(item)
        for key in [
            "body_sha256",
            "character_counter",
            "words_sha256",
            "tables_sha256",
            "warnings",
        ]:
            assert runs[0][key] == runs[1][key], (source, page, key)
        reports.append(
            dict(source=source, page=page, input_sha256=sources[source]["sha256"], runs=runs)
        )
        args.output.write_text(
            json.dumps(
                dict(
                    method=__doc__,
                    cases=reports,
                    source_sha256=runtime,
                    note="Two selected chart pages only; same-code feature off/on, not a complete accuracy or speedup metric.",
                ),
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        print(json.dumps(dict(source=source, page=page, exact_preservation=True)), flush=True)


if __name__ == "__main__":
    main()
