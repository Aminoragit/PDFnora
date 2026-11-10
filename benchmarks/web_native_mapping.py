# SPDX-License-Identifier: Apache-2.0
"""Audit native mapping repairs against unchanged web PDF glyphs and pixels."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def evaluate(number):
    import psutil
    import sailing_pdf
    from sailing_pdf.paper_columnfix import _characters
    source = next(source for source in json.loads(
        (ROOT / 'docs/web-real-corpus.json').read_text(encoding='utf-8'))['sources']
                  if source['id'] == 'tempo-paired-pdf')
    path = ROOT / '.venv/web-real-corpus' / source['filename']
    if hashlib.sha256(path.read_bytes()).hexdigest() != source['sha256']:
        raise ValueError('source_hash_changed')
    process = psutil.Process()
    process.cpu_affinity([process.cpu_affinity()[0]])
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr='off')) as document:
        page = document._load(number - 1, text_only=True)
        try:
            glyphs, chars = _characters(page, document.settings)
            before = {glyph.index: glyph for glyph in glyphs}
        finally:
            page.close()
    started = time.perf_counter()
    with sailing_pdf.open(path) as document:
        page = document[number - 1]
        words = page.get_text('words')
        result = page.extract()
        seconds = time.perf_counter() - started
        after, _ = page._memo['prepared']
        changes = [dict(index=glyph.index, old=before[glyph.index].char, new=glyph.char)
                   for glyph in after if glyph.char != before[glyph.index].char]
        payload = ''.join(block.content if block.type == 'text' else
                          ''.join(cell for row in block.rows for cell in row) if block.type == 'table' else ''
                          for block in result.blocks)
        return dict(page=number, seconds=seconds, input_sha256=source['sha256'], work=page._memo.get('native_mapping_work'),
            changes=changes, source_indices_unchanged=[g.index for g in after] == list(before),
            glyph_boxes_unchanged=all(g.bbox == before[g.index].bbox and g.upright == before[g.index].upright for g in after),
            word_payload_matches_cells_and_prose=''.join(''.join(word[4] for word in words).split()) == ''.join(payload.split()),
            hybrid_blocks=sum(block.source == 'hybrid' for block in result.blocks),
            warnings=list(result.diagnostics.warnings))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--page', type=int, help=argparse.SUPPRESS)
    parser.add_argument('--output', type=Path, default=ROOT / 'docs/web-real-native-mapping-evidence.json')
    args = parser.parse_args()
    if args.page:
        sys.stdin.buffer.read()  # Parent attaches the Windows job before EOF.
        from sailing_pdf._process import child_limits
        child_limits(512, 45)
        print(json.dumps(evaluate(args.page)))
        return
    from sailing_pdf._process import run_bounded
    cases = []
    for number in (17, 19, 22, 23):
        code, data = run_bounded([sys.executable, str(Path(__file__).resolve()), '--page', str(number)],
                                b'', timeout=45, memory_mb=512, max_bytes=200000)
        if code:
            raise RuntimeError('mapping_evidence_worker_failed')
        cases.append(json.loads(data))
        print(json.dumps(cases[-1]), flush=True)
    args.output.write_text(json.dumps(dict(method=__doc__, cases=cases,
        source_sha256={str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
                       for path in (ROOT / 'sailing_pdf').glob('*') if path.suffix in ('.py', '.c')}),
        indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
