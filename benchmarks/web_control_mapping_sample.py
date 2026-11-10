# SPDX-License-Identifier: Apache-2.0
"""Six original pages; missing native control-slot repair off/on, no full corpus."""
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
CASES = [('ipcc-synthesis', 38), ('ipcc-synthesis', 99), ('ipcc-synthesis', 10),
         ('irs-1040-2025', 1), ('tempo-paired-pdf', 17), ('tempo-paired-pdf', 19)]


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def hashes():
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (ROOT / 'sailing_pdf').glob('*') if p.suffix in ('.py', '.c', '.pyd')}


def evaluate(job):
    import psutil
    import sailing_pdf
    from sailing_pdf import _native_mapping, _process
    _process.child_limits(512, 40)
    p = psutil.Process()
    p.cpu_affinity([p.cpu_affinity()[0]])
    path = ROOT / '.venv/web-real-corpus' / job['filename']
    assert hashlib.sha256(path.read_bytes()).hexdigest() == job['sha256']
    if not job['enabled']:
        _native_mapping._missing_candidates = lambda *a: ()
    runtime = hashes()
    started = time.perf_counter()
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr='auto', ocr_languages='eng')) as d:
        page = d[job['page'] - 1]
        result = page.extract()
        words = page.get_text('words')
        body = ''.join(''.join(w[4] for w in words).split())
        payload = ''.join(b.content if b.type == 'text' else ''.join(c for row in b.rows for c in row)
                          if b.type == 'table' else '' for b in result.blocks)
        assert body == ''.join(payload.split())
        glyphs, chars = page._memo['prepared']
        controls = {i: c for i, c in enumerate(chars) if _native_mapping._is_missing(c)}
        edits = [dict(index=g.index, text=g.char, box=[g.x0, g.y0, g.x1, g.y1]) for g in glyphs
                 if g.index in page._memo.get('native_mapping_indices', ())]
        tables = [dict(rows=t.rows, cells=[(c.row, c.column, c.row_span, c.column_span, c.text,
                  (c.bbox.x0, c.bbox.y0, c.bbox.x1, c.bbox.y1)) for c in t.cells]) for t in page.find_tables()]
        report = dict(enabled=job['enabled'], seconds=time.perf_counter()-started, characters=len(body),
            body_sha256=hashlib.sha256(body.encode()).hexdigest(), character_counts=dict(Counter(body)),
            control_slots=controls, mapping_edits=edits, mapping_work=page._memo.get('native_mapping_work'),
            table_sha256=digest(tables), warnings=result.diagnostics.warnings,
            words=[w for w in words if 'different' in w[4]], source_sha256=runtime)
    assert runtime == hashes()
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--child', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.child:
        print(json.dumps(evaluate(json.loads(sys.stdin.buffer.read()))))
        return
    from sailing_pdf._process import run_bounded
    sources = {s['id']: s for name in ('web-real-corpus.json', 'web-real-forms-corpus.json')
               for s in json.loads((ROOT / 'docs' / name).read_text(encoding='utf-8'))['sources']}
    runtime, reports = hashes(), []
    print(json.dumps(dict(original_pages=6, page_executions=12)), flush=True)
    for source, number in CASES:
        runs = []
        for enabled in (False, True):
            job = dict(sources[source], page=number, enabled=enabled)
            code, data = run_bounded([sys.executable, str(Path(__file__).resolve()), '--child', '--output', str(args.output)],
                                    json.dumps(job).encode(), timeout=45, memory_mb=512, max_bytes=500000)
            if code:
                raise RuntimeError(f'control_mapping_worker_failed:{source}:{number}:{code}')
            item = json.loads(data)
            assert item['source_sha256'] == runtime == hashes()
            runs.append(item)
        controls = {int(i): c for i, c in runs[0]['control_slots'].items()}
        additions = [e for e in runs[1]['mapping_edits'] if e['index'] in controls]
        assert Counter(runs[1]['character_counts']) == Counter(runs[0]['character_counts']) + Counter(''.join(e['text'] for e in additions))
        assert runs[0]['table_sha256'] == runs[1]['table_sha256']
        reports.append(dict(source=source, page=number, input_sha256=sources[source]['sha256'], additions=additions, runs=runs))
        args.output.write_text(json.dumps(dict(method=__doc__, page_executions=len(reports)*2,
            limits=dict(cpu_affinity=1, worker_memory_mb=512, timeout_seconds=45), cases=reports,
            note='Same-code feature off/on; capital-mapping repair stays enabled. Exact character-count additions must equal confirmed native control slots. Selected pages, not full-document accuracy or speedup.',
            source_sha256=runtime), ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
        print(json.dumps(dict(source=source, page=number, additions=additions, seconds=[r['seconds'] for r in runs])), flush=True)


if __name__ == '__main__':
    main()
