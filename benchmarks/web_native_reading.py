# SPDX-License-Identifier: Apache-2.0
"""Compare native analysis and native no-table extraction on original web PDFs."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def hashes():
    return {str(path.relative_to(ROOT)):hashlib.sha256(path.read_bytes()).hexdigest()
            for path in (ROOT / 'sailing_pdf').glob('*') if path.suffix in ('.py', '.c')}


def evaluate(job):
    import psutil
    import sailing_pdf
    from sailing_pdf import _process
    _process.child_limits(512, 120)
    process = psutil.Process()
    process.cpu_affinity([process.cpu_affinity()[0]])
    if hashlib.sha256(Path(job['path']).read_bytes()).hexdigest() != job['sha256']:
        raise ValueError('source_hash_changed')
    def no_ocr(*args, **kwargs):
        raise RuntimeError('native_analysis_attempted_ocr')
    _process.run_bounded = no_ocr
    settings = sailing_pdf.Settings(ocr='off')
    runtime = hashes()
    started = time.perf_counter()
    layouts = sailing_pdf.analyze_pdf(job['path'], settings=settings)
    native_seconds = time.perf_counter() - started
    rss_after_native = process.memory_info().rss
    pages = []
    started = time.perf_counter()
    from sailing_pdf.extraction import extract_page
    with sailing_pdf.open(job['path'], settings=settings) as document:
        for i, layout in enumerate(layouts):
            result = extract_page(document, i, 96, tables=False)
            pages.append(dict(page=i + 1, same_text=layout.markdown == result.text,
                native_chars=len(layout.markdown), no_table_chars=len(result.text),
                native_sha256=hashlib.sha256(layout.markdown.encode()).hexdigest(),
                no_table_sha256=hashlib.sha256(result.text.encode()).hexdigest(),
                native_kind=layout.kind, no_table_kind=result.diagnostics.kind,
                native_warnings=list(layout.warnings), no_table_warnings=list(result.diagnostics.warnings)))
    if runtime != hashes():
        raise RuntimeError('runtime_changed_during_audit')
    return dict(source=job['id'], pages=pages, native_seconds=native_seconds,
        no_table_seconds=time.perf_counter() - started, rss_after_native_mib=round(rss_after_native / 1048576, 2),
        summary=dict(pages=len(pages), same_text=sum(page['same_text'] for page in pages)), source_sha256=runtime)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--child', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--only', action='append')
    parser.add_argument('--manifest', type=Path, default=ROOT / 'docs/web-real-corpus.json')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.child:
        print(json.dumps(evaluate(json.loads(sys.stdin.buffer.read()))))
        return
    from sailing_pdf._process import run_bounded
    sources = json.loads(args.manifest.read_text(encoding='utf-8'))['sources']
    runtime, reports = hashes(), []
    for source in sources:
        if not source.get('sha256') or not source['filename'].endswith('.pdf') or args.only and source['id'] not in args.only:
            continue
        job = dict(id=source['id'], path=str(ROOT / '.venv/web-real-corpus' / source['filename']), sha256=source['sha256'])
        try:
            code, data = run_bounded([sys.executable, str(Path(__file__).resolve()), '--child', '--output', str(args.output)],
                                    json.dumps(job).encode(), timeout=125, memory_mb=512, max_bytes=1000000)
            if code:
                raise RuntimeError('native_audit_worker_failed')
            report = json.loads(data)
            if report['source_sha256'] != runtime or runtime != hashes():
                raise RuntimeError('runtime_changed_during_audit')
        except Exception as error:
            report = dict(source=source['id'], error=f'{type(error).__name__}: {error}')
        reports.append(report)
        print(json.dumps({key:value for key,value in report.items() if key not in ('pages','source_sha256')}), flush=True)
        args.output.write_text(json.dumps(dict(method=__doc__, sources=reports, source_sha256=runtime,
            limits=dict(cpu_affinity=1,memory_mb=512,worker_timeout=125),
            note='RSS after native analysis is not peak RSS; no OCR, no generated input, no independent full-page transcription.',
            input_sha256={source['id']:source['sha256'] for source in sources if source.get('sha256')}),
            indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
