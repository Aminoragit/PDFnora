# SPDX-License-Identifier: Apache-2.0
"""Six hash-pinned original pages for native/Python vector-walk comparison."""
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
CASES = [('ipcc-synthesis', 38), ('ipcc-synthesis', 99), ('irs-1040-2025', 1),
         ('tempo-paired-pdf', 19), ('samsung-korean', 62), ('cern-poster', 1)]


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def main():
    import psutil
    import sailing_pdf
    from sailing_pdf import tables
    from sailing_pdf.paper_columnfix import visible_matrix
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    process = psutil.Process()
    process.cpu_affinity([process.cpu_affinity()[0]])
    sources = {s['id']: s for n in ('web-real-corpus.json', 'web-real-forms-corpus.json')
               for s in json.loads((ROOT / 'docs' / n).read_text(encoding='utf-8'))['sources']}
    reports = []
    print(json.dumps(dict(selected_original_pages=len(CASES), rule_engines_per_page=2)), flush=True)
    for source, number in CASES:
        info = sources[source]
        path = ROOT / '.venv/web-real-corpus' / info['filename']
        assert hashlib.sha256(path.read_bytes()).hexdigest() == info['sha256']
        with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr='off')) as document:
            page = document._load(number - 1)
            try:
                started = time.perf_counter()
                native = tables.ruling_edges(page)
                native_seconds = time.perf_counter() - started
                started = time.perf_counter()
                python = tables._python_ruling_edges(page, visible_matrix(page))
                python_seconds = time.perf_counter() - started
                assert native == python
            finally:
                page.close()
            public = document[number - 1]
            result = public.extract()
            words = public.get_text('words')
            payload = ''.join(b.content if b.type == 'text' else ''.join(c for row in b.rows for c in row)
                              if b.type == 'table' else '' for b in result.blocks)
            body = ''.join(''.join(w[4] for w in words).split())
            assert body == ''.join(payload.split())
            grid = [dict(rows=t.rows, cells=[(c.row, c.column, c.row_span, c.column_span, c.text,
                     (c.bbox.x0, c.bbox.y0, c.bbox.x1, c.bbox.y1)) for c in t.cells]) for t in public.find_tables()]
            reports.append(dict(source=source, page=number, input_sha256=info['sha256'],
                native_seconds=native_seconds, python_seconds=python_seconds, rule_sha256=digest(native),
                horizontal=len(native[0]), vertical=len(native[1]), over_budget=native[2],
                body_sha256=hashlib.sha256(body.encode()).hexdigest(), counter_sha256=digest(sorted(Counter(body).items())),
                words_with_coordinates_sha256=digest(words), table_sha256=digest(grid), warnings=result.diagnostics.warnings))
        print(json.dumps(dict(source=source, page=number, rules=[len(native[0]), len(native[1])],
                              over_budget=native[2])), flush=True)
    runtime = {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
               for p in (ROOT / 'sailing_pdf').glob('*') if p.suffix in ('.py', '.c', '.pyd')}
    args.output.write_text(json.dumps(dict(method=__doc__, limits=dict(cpu_affinity=1), cases=reports,
        source_sha256=runtime, note='Six selected originals only. Two rule-reader calls plus one public extraction per page; not whole-document timing or peak memory evidence.'),
        ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
