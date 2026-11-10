# SPDX-License-Identifier: Apache-2.0
"""Compare hybrid paragraph grouping on the same original web pages.

This disables only native paragraph units, not the other current fixes. It is
a payload/order ablation, not a reconstruction of an older library version or
a reading-order accuracy score. No PDF or OCR answer text is generated.
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def check(source, path, number):
    import psutil
    import sailing_pdf
    from sailing_pdf import _ocr
    process = psutil.Process()
    process.cpu_affinity([process.cpu_affinity()[0]])
    compose = _ocr._compose
    settings = sailing_pdf.Settings(ocr_languages=(
        'kor+eng' if source in ('samsung-korean', 'kdi-outlook') else 'eng'))
    results, words, native_paragraphs = [], [], []
    for grouped in (False, True):
        def ablated(page, layout, *args, **kwargs):
            return compose(page, replace(layout, paragraphs=()), *args, **kwargs)
        _ocr._compose = compose if grouped else ablated
        try:
            with sailing_pdf.open(path, settings=settings) as document:
                page = document[number - 1]
                result = page.extract()
                results.append(result)
                words.append([word[4] for word in page.get_text('words')])
                native_paragraphs.append(sum(block.source == 'native' for block in result.blocks))
        finally:
            _ocr._compose = compose
    before, after = results
    payloads = [''.join(block.content if block.type == 'text' else
                       ''.join(cell for row in block.rows for cell in row) if block.type == 'table' else ''
                       for block in result.blocks) for result in results]
    return dict(source=source, page=number,
        source_characters_preserved=Counter(''.join(before.text.split())) == Counter(''.join(after.text.split())),
        normalized_text_equal=' '.join(before.text.split()) == ' '.join(after.text.split()),
        word_multiset_equal=Counter(words[0]) == Counter(words[1]),
        words_follow_text_before_after=[' '.join(value) == ' '.join(result.text.split())
                                        for value, result in zip(words, results)],
        word_payload_sequence_matches_before_after=[
            ''.join(''.join(value).split()) == ''.join(payload.split())
            for value, payload in zip(words, payloads)],
        native_blocks_before_after=native_paragraphs,
        before_after_chars=[len(before.text), len(after.text)])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--before', type=Path, default=ROOT / 'docs/web-real-benchmark-after.json')
    parser.add_argument('--after', type=Path, default=ROOT / 'docs/web-real-benchmark-followup.json')
    parser.add_argument('--output', type=Path, default=ROOT / 'docs/web-real-order-ablation.json')
    parser.add_argument('--case', help=argparse.SUPPRESS)
    args = parser.parse_args()
    sources = {source['id']: source for source in json.loads(
        (ROOT / 'docs/web-real-corpus.json').read_text(encoding='utf-8'))['sources']}
    if args.case:
        source, number = args.case.split(':')
        path = ROOT / '.venv/web-real-corpus' / sources[source]['filename']
        if hashlib.sha256(path.read_bytes()).hexdigest() != sources[source]['sha256']:
            raise ValueError('source_hash_changed')
        print(json.dumps(check(source, path, int(number))))
        return
    from sailing_pdf._process import run_bounded
    before = {source['id']: source for source in json.loads(args.before.read_text(encoding='utf-8'))['sources']}
    after = json.loads(args.after.read_text(encoding='utf-8'))
    hashes = {str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
              for path in (ROOT / 'sailing_pdf').glob('*') if path.suffix in ('.py', '.c')}
    reports = []
    for source in after['sources']:
        prior = {page['page']: page for page in before[source['id']]['runs'][0]['pages']}
        for page in source['runs'][0]['pages']:
            if prior[page['page']]['text_sha256'] == page['text_sha256']:
                continue
            key = f"{source['id']}:{page['page']}"
            started = time.monotonic()
            try:
                code, data = run_bounded([sys.executable, str(Path(__file__).resolve()), '--case', key],
                    b'', timeout=60, memory_mb=512, max_bytes=100000)
                if code:
                    raise RuntimeError('ablation_worker_failed')
                report = json.loads(data)
            except Exception as error:
                report = dict(case=key, error=f'{type(error).__name__}: {error}')
            report['seconds'] = time.monotonic() - started
            reports.append(report)
            print(json.dumps(report), flush=True)
            args.output.write_text(json.dumps(dict(
                method=__doc__, cases=reports, source_sha256=hashes,
                selection_report_sha256={str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
                                         for path in (args.before.resolve(), args.after.resolve())},
                input_sha256={source['id']: source['sha256'] for source in sources.values() if source.get('sha256')}),
                ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
