# SPDX-License-Identifier: Apache-2.0
"""Selected pinned original pages, with an explicit aggregate OCR-frame allowance."""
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
CASES = [('nist-handbook', 41), ('tempo-paired-pdf', 17)]


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def hashes():
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (ROOT / 'sailing_pdf').glob('*') if p.suffix in ('.py', '.c', '.pyd')}


def evaluate(job):
    import psutil
    from PIL import Image
    import sailing_pdf
    from sailing_pdf import _ocr, _process
    _process.child_limits(512, 40)
    process = psutil.Process()
    process.cpu_affinity([process.cpu_affinity()[0]])
    path = ROOT / '.venv/web-real-corpus' / job['filename']
    assert hashlib.sha256(path.read_bytes()).hexdigest() == job['sha256']
    original = _process.run_bounded
    batches, used = [], 0

    def run(command, payload, **kwargs):
        nonlocal used
        with Image.open(io.BytesIO(payload)) as frames:
            count = frames.n_frames
            pixels = 0
            for i in range(count):
                frames.seek(i)
                pixels += frames.width * frames.height
        if used + count > job['frame_allowance']:
            raise RuntimeError('selected_ocr_frame_allowance_exceeded')
        used += count
        started = time.perf_counter()
        code, output = original(command, payload, **kwargs)
        batches.append(dict(frames=count, pixels=pixels, code=code,
            output_sha256=hashlib.sha256(output).hexdigest(), seconds=time.perf_counter()-started))
        return code, output

    _process.run_bounded = _ocr.run_bounded = run
    started = time.perf_counter()
    settings = sailing_pdf.Settings(
        ocr='force' if job['id'] == 'nist-handbook' else 'auto', ocr_languages='eng',
        tesseract_command=job.get('tesseract_command', 'auto'),
        tessdata_dir=job.get('tessdata_dir'), ocr_refine=job.get('ocr_refine', True))
    from sailing_pdf._ocr_runtime import TESSDATA
    model_dir = Path(settings.tessdata_dir) if settings.tessdata_dir else TESSDATA
    model_files = [model_dir / (language + '.traineddata') for language in settings.ocr_languages.split('+')]
    model_evidence = {p.name: dict(bytes=p.stat().st_size, sha256=hashlib.sha256(p.read_bytes()).hexdigest())
                      for p in model_files if p.is_file()}
    with sailing_pdf.open(path, settings=settings) as document:
        page = document[job['page']-1]
        result = page.extract()
        words = page.get_text('words')
        tables = [dict(rows=t.rows, cells=[(c.row, c.column, c.row_span, c.column_span, c.text,
            (c.bbox.x0, c.bbox.y0, c.bbox.x1, c.bbox.y1)) for c in t.cells]) for t in page.find_tables()]
        evidence = dict(text=result.text, words=words, tables=tables, warnings=result.diagnostics.warnings)
    report = dict(source=job['id'], page=job['page'], input_sha256=job['sha256'],
        evidence_sha256=digest(evidence), characters=len(result.text), word_count=len(words),
        seconds=time.perf_counter()-started, batches=batches, ocr_frames=used,
        parent_peak_rss_bytes=process.memory_info().peak_wset, source_sha256=hashes(),
        configuration=dict(ocr=settings.ocr, ocr_languages=settings.ocr_languages,
            ocr_refine=settings.ocr_refine, tesseract_command=settings.tesseract_command,
            tessdata_dir=str(model_dir.resolve()), models=model_evidence))
    if job.get('details'):
        report['evidence'] = evidence
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--child', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--frame-allowance', type=int, default=120)
    parser.add_argument('--source', choices=[source for source, _ in CASES])
    parser.add_argument('--tesseract-command', default='auto')
    parser.add_argument('--details', action='store_true')
    parser.add_argument('--tessdata-dir')
    parser.add_argument('--no-refine', action='store_true')
    args = parser.parse_args()
    if args.child:
        print(json.dumps(evaluate(json.loads(sys.stdin.buffer.read()))))
        return
    from sailing_pdf._process import run_bounded
    sources = {s['id']: s for s in json.loads((ROOT/'docs/web-real-corpus.json').read_text(encoding='utf-8'))['sources']}
    runtime, reports, used = hashes(), [], 0
    selected = [(source, page) for source, page in CASES if args.source is None or source == args.source]
    print(json.dumps(dict(cases=selected, page_executions=len(selected), ocr_frame_allowance=args.frame_allowance,
        cpu_affinity=1, memory_mb=512, timeout_per_page=45)), flush=True)
    for source, number in selected:
        job = dict(sources[source], page=number, frame_allowance=args.frame_allowance-used,
                   tesseract_command=args.tesseract_command, details=args.details,
                   tessdata_dir=args.tessdata_dir, ocr_refine=not args.no_refine)
        code, data = run_bounded([sys.executable, str(Path(__file__).resolve()), '--child', '--output', str(args.output)],
            json.dumps(job).encode(), timeout=45, memory_mb=512, max_bytes=500000)
        if code:
            raise RuntimeError(f'ocr_admission_worker_failed:{source}:{number}:{code}')
        item = json.loads(data)
        assert item['source_sha256'] == runtime == hashes()
        used += item['ocr_frames']
        reports.append(item)
        args.output.write_text(json.dumps(dict(method=__doc__, cases=reports, page_executions=len(reports),
            ocr_frame_executions=used, source_sha256=runtime,
            note='Parent peak RSS excludes OCR children. Exact output conservation is not a complete accuracy metric.'),
            ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
        print(json.dumps(dict(source=source, page=number, frames=item['ocr_frames'], seconds=item['seconds'])), flush=True)


if __name__ == '__main__':
    main()
