# SPDX-License-Identifier: Apache-2.0
"""Compare real chart labels and reading order under PSM 6 and automatic layout."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
from pathlib import Path
import sys
import time
import unicodedata

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def hashes():
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (ROOT / 'sailing_pdf').glob('*') if p.suffix in ('.py', '.c')}


def normalize(value):
    return ''.join(unicodedata.normalize('NFKC', value).split())


def evaluate(job):
    import psutil
    from PIL import Image
    import sailing_pdf
    from sailing_pdf import _ocr
    from sailing_pdf._process import child_limits
    child_limits(512, 45)
    process = psutil.Process()
    process.cpu_affinity([process.cpu_affinity()[0]])
    runtime = hashes()
    path = Path(job['path'])
    if hashlib.sha256(path.read_bytes()).hexdigest() != job['sha256']:
        raise ValueError('source_hash_changed')
    calls, run = [], _ocr.run_bounded

    def traced(command, payload, **kwargs):
        with Image.open(io.BytesIO(payload)) as image:
            pixels = 0
            for i in range(image.n_frames):
                image.seek(i)
                pixels += image.width * image.height
            frames = image.n_frames
        started = time.perf_counter()
        result = run(command, payload, **kwargs)
        calls.append(dict(psm=int(command[command.index('--psm') + 1]),
                          seconds=time.perf_counter() - started, frames=frames, pixels=pixels, code=result[0]))
        return result

    _ocr.run_bounded = traced
    settings = sailing_pdf.Settings(ocr_languages='eng', ocr_psm=job['psm'])
    started = time.perf_counter()
    with sailing_pdf.open(path, settings=settings) as document:
        page = document[job['page'] - 1]
        result = page.extract()
        words = page.get_text('words')
        labels = []
        for label in job['labels']:
            box = label['box']
            selected = [(i, w) for i, w in enumerate(words)
                        if box[0] <= (w[0] + w[2]) / 2 <= box[2] and box[1] <= (w[1] + w[3]) / 2 <= box[3]]
            text = ''.join(w[4] for _, w in selected)
            if label['kind'] == 'legend':
                text = text.strip('—–_-')
            labels.append(dict(id=label['id'], kind=label['kind'], expected=label['text'], actual=text,
                               exact=normalize(text) == normalize(label['text']),
                               first_word=min((i for i, _ in selected), default=None)))
        ticks = [label['first_word'] for label in labels if label['kind'] == 'x_tick']
        ordered = all(i is not None for i in ticks) and ticks == sorted(ticks)
        confidence = page._memo['ocr_lines'][1]
        panels = len(page._memo.get('human_row_containers', ()))
        work = {key: page._memo.get(key, {}) for key in ('ocr_axis_work', 'ocr_region_work')}
        axis_labels = [line.text for line in page._memo.get('human_reading_lines', ())
                       if getattr(line, 'axis_label', False)]
    assert runtime == hashes()
    return dict(source=job['source'], page=job['page'], mode=job['mode'], repeat=job['repeat'],
        seconds=time.perf_counter() - started, calls=calls, confidence=confidence,
        axis_panels=panels, axis_labels=axis_labels, work=work,
        labels=labels, warnings=list(result.diagnostics.warnings),
        text_sha256=hashlib.sha256(result.text.encode()).hexdigest(),
        summary=dict(total=len(labels), exact=sum(c['exact'] for c in labels),
                     x_ticks_exact=sum(c['exact'] for c in labels if c['kind'] == 'x_tick'),
                     legends_exact=sum(c['exact'] for c in labels if c['kind'] == 'legend'),
                     y_labels_exact=sum(c['exact'] for c in labels if c['kind'] == 'y_label'),
                     tick_regions_in_verified_order=ordered), source_sha256=runtime)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--child', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--repeats', type=int, default=2)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.child:
        print(json.dumps(evaluate(json.loads(sys.stdin.buffer.read()))))
        return
    from sailing_pdf._process import run_bounded
    manifest = json.loads((ROOT / 'docs/web-real-corpus.json').read_text(encoding='utf-8'))
    sources = {source['id']: source for source in manifest['sources']}
    references = json.loads((ROOT / 'docs/web-real-chart-labels.json').read_text(encoding='utf-8'))
    runtime, reports = hashes(), []
    for case in references['cases']:
        source = sources[case['source']]
        for repeat in range(args.repeats):
            for mode, psm in [('single_block', 6), ('automatic', 0)]:
                job = dict(**case, path=str(ROOT / '.venv/web-real-corpus' / source['filename']),
                           sha256=source['sha256'], mode=mode, psm=psm, repeat=repeat)
                code, output = run_bounded([sys.executable, str(Path(__file__).resolve()), '--child', '--output', str(args.output)],
                    json.dumps(job).encode(), timeout=50, memory_mb=512, max_bytes=1_000_000)
                if code:
                    raise RuntimeError('chart_audit_worker_failed')
                report = json.loads(output)
                assert report['source_sha256'] == runtime == hashes()
                reports.append(report)
                print(json.dumps({key: report[key] for key in ('source', 'page', 'mode', 'repeat', 'seconds', 'summary')}), flush=True)
    args.output.write_text(json.dumps(dict(method=__doc__, runs=reports, source_sha256=runtime,
        input_sha256={case['source']: sources[case['source']]['sha256'] for case in references['cases']},
        reference_sha256=hashlib.sha256((ROOT / 'docs/web-real-chart-labels.json').read_bytes()).hexdigest(),
        limits=dict(cpu_affinity=1, memory_mb=512, worker_timeout=50),
        note='PSM 6 is a configuration ablation using the same current runtime and unchanged original PDF. '
             '52 selected chart labels, including failed labels, are not whole-page accuracy. '
             'The unchanged reference includes a date partially covered by a visible emphasis frame on page 9; '
             'missing occluded digits are not inferred. '
             'Timings include word output and reference matching on a nonexclusive host.'),
        ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
