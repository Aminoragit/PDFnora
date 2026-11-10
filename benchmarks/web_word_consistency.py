# SPDX-License-Identifier: Apache-2.0
"""Compare word and block/cell payloads on complete, unchanged real web PDFs.

This is API consistency, not independent text accuracy: two APIs can agree on
the same wrong text. No document transcription or generated PDF is an input.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def runtime_hashes():
    return {str(path.relative_to(ROOT)):hashlib.sha256(path.read_bytes()).hexdigest()
            for path in (ROOT / 'sailing_pdf').glob('*') if path.suffix in ('.py', '.c')}


def evaluate(job):
    import psutil
    import sailing_pdf
    from sailing_pdf._process import child_limits
    child_limits(512, 180)
    process = psutil.Process()
    process.cpu_affinity([process.cpu_affinity()[0]])
    hashes = runtime_hashes()
    path = Path(job['path'])
    if hashlib.sha256(path.read_bytes()).hexdigest() != job['sha256']:
        raise ValueError('source_hash_changed')
    started, pages = time.perf_counter(), []
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr_languages=job['languages'])) as document:
        for index in range(len(document)):
            page = document[index]
            result = page.extract()
            words = page.get_text('words')
            payload = ''.join(block.content if block.type == 'text' else
                              ''.join(cell for row in block.rows for cell in row) if block.type == 'table' else ''
                              for block in result.blocks)
            payload = ''.join(payload.split())
            word_text = ''.join(''.join(word[4] for word in words).split())
            mismatch = next((i for i, (a, b) in enumerate(zip(payload, word_text)) if a != b),
                            min(len(payload), len(word_text)))
            invalid = sum(not all(math.isfinite(v) for v in word[:4]) or
                          not (0 <= word[0] < word[2] <= page.rect.width + .01
                               and 0 <= word[1] < word[3] <= page.rect.height + .01) for word in words)
            pages.append(dict(page=index + 1, exact_character_sequence=payload == word_text,
                same_character_multiset=Counter(payload) == Counter(word_text),
                block_cell_chars=len(payload), word_chars=len(word_text), words=len(words),
                block_cell_sha256=hashlib.sha256(payload.encode()).hexdigest(),
                word_sha256=hashlib.sha256(word_text.encode()).hexdigest(),
                first_mismatch=None if payload == word_text else mismatch, invalid_word_boxes=invalid,
                warnings=list(result.diagnostics.warnings)))
    if hashes != runtime_hashes():
        raise RuntimeError('runtime_changed_during_audit')
    return dict(source=job['id'], seconds=time.perf_counter() - started, pages=pages, source_sha256=hashes,
        summary=dict(pages=len(pages), sequence_matches=sum(p['exact_character_sequence'] for p in pages),
                     multiset_matches=sum(p['same_character_multiset'] for p in pages),
                     invalid_word_boxes=sum(p['invalid_word_boxes'] for p in pages)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--child', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--only', action='append')
    parser.add_argument('--manifest', type=Path, default=ROOT / 'docs/web-real-corpus.json')
    parser.add_argument('--output', type=Path, default=ROOT / 'docs/web-real-word-consistency.json')
    args = parser.parse_args()
    if args.child:
        job = json.loads(sys.stdin.buffer.read())  # Wait until parent's memory job is attached.
        print(json.dumps(evaluate(job)))
        return
    from sailing_pdf._process import run_bounded
    sources = json.loads(args.manifest.read_text(encoding='utf-8'))['sources']
    reports = []
    hashes = runtime_hashes()
    for source in sources:
        if not source.get('sha256') or not source['filename'].endswith('.pdf') or args.only and source['id'] not in args.only:
            continue
        job = dict(id=source['id'], path=str(ROOT / '.venv/web-real-corpus' / source['filename']),
                   sha256=source['sha256'], languages='kor+eng' if source['id'] in ('samsung-korean', 'kdi-outlook') else 'eng')
        try:
            code, data = run_bounded([sys.executable, str(Path(__file__).resolve()), '--child'],
                json.dumps(job).encode(), timeout=185, memory_mb=512, max_bytes=1000000)
            if code:
                raise RuntimeError('word_consistency_worker_failed')
            report = json.loads(data)
            if report['source_sha256'] != hashes or runtime_hashes() != hashes:
                raise RuntimeError('runtime_changed_during_audit')
        except Exception as error:
            report = dict(source=source['id'], error=f'{type(error).__name__}: {error}')
        reports.append(report)
        print(json.dumps({key:value for key,value in report.items() if key not in ('pages', 'source_sha256')}), flush=True)
        args.output.write_text(json.dumps(dict(method=__doc__, sources=reports,
            source_sha256=hashes,
            input_sha256={source['id']:source['sha256'] for source in sources if source.get('sha256')}),
            indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
