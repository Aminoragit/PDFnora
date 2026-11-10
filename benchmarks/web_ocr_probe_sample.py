# SPDX-License-Identifier: Apache-2.0
"""Four pinned originals, OCR image probing and scan scale only; no OCR execution."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
CASES = [('nist-handbook', 23), ('kdi-outlook', 113), ('irs-1040-2025', 1), ('tempo-paired-pdf', 17)]


def hashes():
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (ROOT/'sailing_pdf').glob('*') if p.suffix in ('.py', '.c', '.pyd')}


def evaluate(job):
    import psutil
    import sailing_pdf
    from sailing_pdf import _ocr
    from sailing_pdf.paper_columnfix import _characters
    from sailing_pdf._process import child_limits
    child_limits(512, 10)
    process = psutil.Process()
    process.cpu_affinity([process.cpu_affinity()[0]])
    path = ROOT/'.venv/web-real-corpus'/job['filename']
    assert hashlib.sha256(path.read_bytes()).hexdigest() == job['sha256']
    settings = sailing_pdf.Settings(ocr_refine=False)
    with sailing_pdf.open(path, settings=settings) as document:
        page = document._load(job['page']-1)
        try:
            glyphs, _ = _characters(page, settings)
            memo = {}
            started = time.perf_counter()
            detected = _ocr.needs_full_page(page, settings, memo, glyphs)
            probe_seconds = time.perf_counter()-started
            started = time.perf_counter()
            scale = _ocr._scan_scale(page, 300/72)
            scale_seconds = time.perf_counter()-started
        finally:
            page.close()
    return dict(source=job['id'], page=job['page'], input_sha256=job['sha256'],
        detected=detected, scale=scale, memo=memo, probe_seconds=probe_seconds,
        scale_seconds=scale_seconds, source_sha256=hashes())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--child', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.child:
        print(json.dumps(evaluate(json.loads(sys.stdin.buffer.read()))))
        return
    from sailing_pdf._process import run_bounded
    sources = {s['id']: s for name in ('web-real-corpus.json','web-real-forms-corpus.json')
        for s in json.loads((ROOT/'docs'/name).read_text(encoding='utf-8'))['sources']}
    runtime, reports = hashes(), []
    print(json.dumps(dict(cases=CASES, page_executions=4, ocr_executions=0,
        cpu_affinity=1, memory_mb=512, timeout=15)), flush=True)
    for source, page in CASES:
        code, data = run_bounded([sys.executable, str(Path(__file__).resolve()), '--child', '--output', str(args.output)],
            json.dumps(dict(sources[source],page=page)).encode(), timeout=15,memory_mb=512,max_bytes=100000)
        if code:
            raise RuntimeError(f'ocr_probe_sample_failed:{source}:{page}:{code}')
        case = json.loads(data)
        assert case['source_sha256'] == runtime == hashes()
        reports.append(case)
        args.output.write_text(json.dumps(dict(method=__doc__,cases=reports,source_sha256=runtime),
            ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        print(json.dumps({k:case[k] for k in ('source','page','detected','scale','probe_seconds','scale_seconds')}),flush=True)


if __name__ == '__main__':
    main()
