# SPDX-License-Identifier: Apache-2.0
"""Ablate broad-fill filtering on unchanged official operational PDF forms."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def hashes():
    return {str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in (ROOT / 'sailing_pdf').glob('*') if path.suffix in ('.py', '.c')}


def evaluate(job):
    import psutil
    import sailing_pdf
    from sailing_pdf import _table_backgrounds
    from sailing_pdf.extraction import _table_strings
    from sailing_pdf._process import child_limits
    child_limits(512, 45)
    process = psutil.Process()
    process.cpu_affinity([process.cpu_affinity()[0]])
    runtime = hashes()
    path = Path(job['path'])
    if hashlib.sha256(path.read_bytes()).hexdigest() != job['sha256']:
        raise ValueError('source_hash_changed')
    if not job['filter_background']:
        _table_backgrounds.filter_edges = lambda page, glyphs, horizontal, vertical, *a: (horizontal, vertical)
    pages = []
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr_languages='eng')) as document:
        for page in document:
            result = page.extract()
            words = page.get_text('words')
            body = ''.join(block.content if block.type == 'text' else
                           ''.join(cell for row in block.rows for cell in row) if block.type == 'table' else ''
                           for block in result.blocks)
            body = ''.join(body.split())
            word_text = ''.join(''.join(word[4] for word in words).split())
            references = [label for case in job['cases'] if case['page'] == result.number
                          for label in case['contains']]
            labels = [dict(expected=label, exact=label in result.text) for label in references]
            tables = page.find_tables()
            pages.append(dict(page=result.number, text_sha256=hashlib.sha256(result.text.encode()).hexdigest(),
                body_sha256=hashlib.sha256(body.encode()).hexdigest(),
                character_multiset_sha256=hashlib.sha256(json.dumps(sorted(Counter(body).items()),
                    ensure_ascii=True).encode()).hexdigest(),
                word_sequence_exact=body == word_text,
                invalid_word_boxes=sum(not (0 <= w[0] < w[2] <= page.rect.width
                                           and 0 <= w[1] < w[3] <= page.rect.height) for w in words),
                tables=[dict(rows=len(table.rows), columns=len(table.rows[0]), cells=len(table.cells),
                    merged_html=table.markdown.startswith('<table>'),
                    plain_separators=table.content.count(' | '),
                    rectangular_plain_separators=_table_strings([list(row) for row in table.rows])[1].count(' | '),
                    grid_sha256=hashlib.sha256(json.dumps(table.rows, ensure_ascii=True).encode()).hexdigest(),
                    markdown_chars=len(table.markdown)) for table in tables],
                labels=labels, warnings=list(result.diagnostics.warnings)))
    assert hashes() == runtime
    return dict(source=job['source'], filter_background=job['filter_background'], pages=pages,
                source_sha256=runtime, input_sha256=job['sha256'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--child', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.child:
        print(json.dumps(evaluate(json.loads(sys.stdin.buffer.read()))))
        return
    from sailing_pdf._process import run_bounded
    manifest = ROOT / 'docs/web-real-forms-corpus.json'
    reference = ROOT / 'docs/web-real-forms-labels.json'
    sources = json.loads(manifest.read_text(encoding='utf-8'))['sources']
    cases = json.loads(reference.read_text(encoding='utf-8'))['cases']
    runtime, runs = hashes(), []
    for source in sources:
        for enabled in (False, True):
            job = dict(source=source['id'], path=str(ROOT / '.venv/web-real-corpus' / source['filename']),
                       sha256=source['sha256'], cases=[case for case in cases if case['source'] == source['id']],
                       filter_background=enabled)
            code, output = run_bounded([sys.executable, str(Path(__file__).resolve()), '--child', '--output', str(args.output)],
                json.dumps(job).encode(), timeout=50, memory_mb=512, max_bytes=1_000_000)
            if code:
                raise RuntimeError('form_quality_worker_failed')
            result = json.loads(output)
            assert result['source_sha256'] == runtime == hashes()
            assert len(result['pages']) == source['pages']
            runs.append(result)
    for source in sources:
        pair = [run for run in runs if run['source'] == source['id']]
        for before, after in zip(pair[0]['pages'], pair[1]['pages']):
            assert before['character_multiset_sha256'] == after['character_multiset_sha256']
            assert before['word_sequence_exact'] and after['word_sequence_exact']
            assert not before['invalid_word_boxes'] and not after['invalid_word_boxes']
    args.output.write_text(json.dumps(dict(method=__doc__, runs=runs, source_sha256=runtime,
        input_sha256={s['id']:s['sha256'] for s in sources},
        manifest_sha256=hashlib.sha256(manifest.read_bytes()).hexdigest(),
        reference_sha256=hashlib.sha256(reference.read_bytes()).hexdigest(),
        note='Same-code geometric filtering ablation, not a previous runtime. Seven selected complete label strings '
             'are independent references. Character conservation and API agreement do not prove full-form reading order '
             'or field-state semantics. No fields are filled or generated. CPU affinity 1, 512 MiB/45s child limit.'),
        ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps([dict(source=run['source'], enabled=run['filter_background'],
        labels_exact=sum(label['exact'] for page in run['pages'] for label in page['labels']),
        labels_total=sum(len(page['labels']) for page in run['pages'])) for run in runs]))


if __name__ == '__main__':
    main()
