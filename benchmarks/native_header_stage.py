# SPDX-License-Identifier: Apache-2.0
"""One original page, one extraction, then one old/new replay per captured THR call."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
import time
import types

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OLD_HEADERS = '''        headers = [e for e in region if e.kind == "text"
                   and e.bbox.width >= bounds.width * 0.68
                   and e.bbox.height <= max(44, height * 0.12)
                   # A wide instruction beside input labels is still one column.
                   # Its text box must reach the other column's starts before it
                   # can split that column's flow as a spanning heading.
                   and sum(other.bbox.x0 > e.bbox.x1 + max(5, width * .008)
                           for other in narrow) < 2] if len(narrow) >= 4 else []
'''


def baseline(source):
    """Restore one reviewed block in memory; authenticate against the saved old hash."""
    start = source.index('        headers = [e for e in region if e.kind == "text"')
    end = source.index('        if headers:\n            header = min(headers', start)
    restored = source[:start] + OLD_HEADERS + source[end:]
    expected = json.loads((ROOT/'docs/native-header-comparison-review-2026-10-30.json').read_text())['before_human_order_sha256']
    assert expected in {hashlib.sha256(restored.encode()).hexdigest(),
                        hashlib.sha256(restored.replace('\n', '\r\n').encode()).hexdigest()}
    module = types.ModuleType('sailing_pdf._header_before')
    module.__package__ = 'sailing_pdf'
    sys.modules[module.__name__] = module
    exec(compile(restored, '<authenticated-header-before>', 'exec'), module.__dict__)
    return module.order_elements, expected


def payload(result):
    return result.keys, result.paths, result.warnings


def evaluate(job):
    import psutil
    import sailing_pdf
    from sailing_pdf import _human_order as human, _process
    _process.child_limits(512, 10)
    process = psutil.Process()
    process.cpu_affinity([process.cpu_affinity()[0]])
    source_path = Path(human.__file__)
    source = source_path.read_text(encoding='utf-8')
    before, before_hash = baseline(source)
    current = human.order_elements
    decision_line = source.splitlines().index('        if len(headers) == 1:') + 1
    captures, decisions, busy = [], [], False

    def trace(frame, event, _arg):
        if frame.f_globals is not human.__dict__:
            return None
        if event == 'line' and frame.f_code.co_name == 'visit' and frame.f_lineno == decision_line:
            n, h = len(frame.f_locals['narrow']), len(frame.f_locals['headers'])
            decisions.append(dict(narrow=n, candidates=h, old_start_comparisons=n*h,
                new_start_comparison_upper_bound=0 if h == 0 else n if h == 1 else 2*n+h))
        return trace

    def capture(elements, *args, **kwargs):
        nonlocal busy
        items = tuple(elements)
        if busy:
            return current(items, *args, **kwargs)
        if len(captures) >= 16:
            raise RuntimeError('selected_capture_limit')
        busy = True
        try:
            result = current(items, *args, **kwargs)
        finally:
            busy = False
        captures.append((items, args, kwargs, payload(result)))
        return result

    def forbidden(*_a, **_k):
        raise RuntimeError('selected_native_probe_started_ocr')

    _process.run_bounded = forbidden
    path = ROOT/'.venv/web-real-corpus'/job['filename']
    assert hashlib.sha256(path.read_bytes()).hexdigest() == job['sha256']
    previous_trace = sys.gettrace()
    human.order_elements = capture
    sys.settrace(trace)
    try:
        with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr='off')) as document:
            document[job['page']-1].extract()
    finally:
        human.order_elements = current
        sys.settrace(previous_trace)
    replays = []
    for elements, args, kwargs, expected in captures:
        times, outputs = {}, {}
        for name, function in [('before', before), ('current', current)]:
            started = time.perf_counter()
            outputs[name] = payload(function(elements, *args, **kwargs))
            times[name] = time.perf_counter()-started
        assert outputs['before'] == outputs['current'] == expected
        replays.append(dict(elements=len(elements),seconds=times,keys_paths_warnings_equal=True))
    return dict(source=job['id'],page=job['page'],input_sha256=job['sha256'],
        baseline_source_sha256=before_hash,current_source_sha256=hashlib.sha256(source_path.read_bytes()).hexdigest(),
        original_page_executions=1,root_calls_captured=len(captures),metadata_replays=len(replays)*2,
        comparison_counts_are_derived_from_observed_regions=True,
        decisions=decisions,replays=replays,limits=dict(cpu_affinity=1,memory_mb=512,worker_timeout=15),
        note='Trace used only during input capture; replay timings are untraced single calls in fixed old/new order. No general speedup or whole-page timing claim.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', choices=['irs-1040-2025','cern-poster'], default='irs-1040-2025')
    parser.add_argument('--child', action='store_true',help=argparse.SUPPRESS)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.child:
        print(json.dumps(evaluate(json.loads(sys.stdin.buffer.read()))))
        return
    from sailing_pdf._process import run_bounded
    sources = json.loads((ROOT/'docs/native-header-source-manifest.json').read_text())['sources']
    job = dict(next(s for s in sources if s['id']==args.source),page=1)
    print(json.dumps(dict(source=args.source,original_pages=1,max_root_captures=16,
        max_metadata_replays=32,ocr='off',cpu_affinity=1,memory_mb=512,timeout_seconds=15)),flush=True)
    code,data = run_bounded([sys.executable,str(Path(__file__).resolve()),'--child','--output',str(args.output)],
        json.dumps(job).encode(),timeout=15,memory_mb=512,max_bytes=200000)
    if code:
        raise RuntimeError(f'stage_worker_failed:{code}')
    report=json.loads(data)
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(root_calls=report['root_calls_captured'],metadata_replays=report['metadata_replays'],
        multi_candidate_regions=sum(d['candidates']>1 for d in report['decisions']),replays=report['replays'])),flush=True)


if __name__ == '__main__':
    main()
