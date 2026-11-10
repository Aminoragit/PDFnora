# SPDX-License-Identifier: Apache-2.0
"""Eight original pages, feature off/on; never expand into a whole-corpus run."""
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
         ('irs-1040-2025', 1), ('uscis-i9', 1), ('tempo-paired-pdf', 19),
         ('samsung-korean', 62), ('nasa-eclipse', 17)]


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def hashes():
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (ROOT / 'sailing_pdf').glob('*') if p.suffix in ('.py', '.c')}


def evaluate(job):
    import psutil
    import sailing_pdf
    from sailing_pdf import _native_plot_panels, _native_curved_lines, _native_panel_zones, _ocr, _process
    _process.child_limits(512, 40)
    process = psutil.Process()
    process.cpu_affinity([process.cpu_affinity()[0]])
    path = ROOT / '.venv/web-real-corpus' / job['filename']
    if hashlib.sha256(path.read_bytes()).hexdigest() != job['sha256']:
        raise ValueError('original_input_hash_changed')
    if not job['enabled']:
        if job['feature'] == 'curved':
            def unchanged(*a, **k):
                k.get('_work', {}).update(limited=False)
                return ()
            _native_curved_lines.find = unchanged
        elif job['feature'] == 'zones':
            def unchanged(*a, **k):
                k.get('_work', {}).update(limited=False)
                return None
            _native_panel_zones.splitter = unchanged
        elif job['feature'] == 'unit_bridge':
            from sailing_pdf import paper_columnfix
            original_side = paper_columnfix._side_paragraphs
            def no_bridge(*a, **k):
                k['_bridge_budget'] = 0
                return original_side(*a, **k)
            paper_columnfix._side_paragraphs = no_bridge
            _native_plot_panels._side_paragraphs = no_bridge
        else:
            _native_plot_panels.layout = lambda *a: None
    def forbidden(*a, **k):
        raise RuntimeError('native_panel_sample_started_ocr')
    _ocr.run_bounded = forbidden
    runtime = hashes()
    started = time.perf_counter()
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr='off')) as document:
        page = document[job['page'] - 1]
        result = page.extract()
        words = page.get_text('words')
        body = ''.join(result.text.split())
        payload = ''.join(b.content if b.type == 'text' else ''.join(c for row in b.rows for c in row)
                          if b.type == 'table' else '' for b in result.blocks)
        word_body = ''.join(''.join(w[4] for w in words).split())
        assert ''.join(payload.split()) == word_body
        invalid = sum(not (0 <= w[0] < w[2] <= page.rect.width and 0 <= w[1] < w[3] <= page.rect.height)
                      for w in words)
        assert not invalid
        tables = [dict(rows=t.rows, cells=[(c.row, c.column, c.row_span, c.column_span, c.text,
                  (c.bbox.x0, c.bbox.y0, c.bbox.x1, c.bbox.y1)) for c in t.cells]) for t in page.find_tables()]
        headings = [b.content for b in result.blocks if b.type == 'text'
                    and b.content.startswith(tuple(f'{c}) ' for c in 'abcdefgh'))]
        report = dict(enabled=job['enabled'], seconds=time.perf_counter() - started,
                      characters=len(word_body), counter_sha256=digest(sorted(Counter(word_body).items())),
                      word_sha256=hashlib.sha256(word_body.encode()).hexdigest(),
                      text_sha256=hashlib.sha256(body.encode()).hexdigest(), table_sha256=digest(tables),
                      kind=result.diagnostics.kind, headings=headings, invalid_word_boxes=invalid,
                      warnings=result.diagnostics.warnings, rss_after_mib=process.memory_info().rss / 1048576,
                      source_sha256=runtime)
    assert runtime == hashes()
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--child', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--feature', choices=('panels', 'curved', 'zones', 'unit_bridge'), default='panels')
    args = parser.parse_args()
    if args.child:
        print(json.dumps(evaluate(json.loads(sys.stdin.buffer.read()))))
        return
    from sailing_pdf._process import run_bounded
    sources = {s['id']: s for name in ('web-real-corpus.json', 'web-real-forms-corpus.json')
               for s in json.loads((ROOT / 'docs' / name).read_text(encoding='utf-8'))['sources']}
    runtime, reports = hashes(), []
    print(json.dumps(dict(selected_pages=len(CASES), actual_page_executions=len(CASES) * 2)), flush=True)
    for source, page in CASES:
        runs = []
        for enabled in (False, True):
            job = dict(sources[source], page=page, enabled=enabled, feature=args.feature)
            code, data = run_bounded([sys.executable, str(Path(__file__).resolve()), '--child', '--output', str(args.output)],
                                    json.dumps(job).encode(), timeout=45, memory_mb=512, max_bytes=150000)
            if code:
                raise RuntimeError(f'panel_sample_worker_failed: {source}:{page}:{code}')
            report = json.loads(data)
            assert report['source_sha256'] == runtime == hashes()
            runs.append(report)
        assert runs[0]['counter_sha256'] == runs[1]['counter_sha256']
        assert runs[0]['table_sha256'] == runs[1]['table_sha256']
        reports.append(dict(source=source, page=page, input_sha256=sources[source]['sha256'], runs=runs))
        args.output.write_text(json.dumps(dict(method=__doc__, feature=args.feature, actual_page_executions=len(reports) * 2,
            limits=dict(cpu_affinity=1, worker_memory_mb=512, timeout_seconds=45),
            note='RSS after extraction is not peak RSS. Same-runtime configuration ablation; not a previous complete runtime or full-document accuracy.',
            cases=reports, source_sha256=runtime), ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print(json.dumps(dict(source=source, page=page, same_sequence=runs[0]['word_sha256'] == runs[1]['word_sha256'],
                              kinds=[r['kind'] for r in runs])), flush=True)


if __name__ == '__main__':
    main()
