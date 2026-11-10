# SPDX-License-Identifier: Apache-2.0
"""Ablate differential visibility on unchanged official slide PDFs, with visible controls."""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def hashes():
    return {str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in (ROOT / 'sailing_pdf').glob('*') if path.suffix in ('.py', '.c')}


def pixels(page):
    bitmap = page.render(scale=1, may_draw_forms=False)
    try:
        with bitmap.to_pil() as view:
            return hashlib.sha256(view.tobytes()).hexdigest()
    finally:
        bitmap.close()


def evaluate(job):
    import psutil
    import sailing_pdf
    from sailing_pdf import _native_visibility as visibility, _process
    from sailing_pdf.paper_columnfix import _characters, apply_rect, visible_matrix, Box
    _process.child_limits(512, 55)
    process = psutil.Process()
    process.cpu_affinity([process.cpu_affinity()[0]])
    runtime = hashes()
    path = Path(job['path'])
    if hashlib.sha256(path.read_bytes()).hexdigest() != job['sha256']:
        raise ValueError('source_hash_changed')

    def no_ocr(*args, **kwargs):
        raise RuntimeError('visibility_started_ocr')
    _process.run_bounded = no_ocr
    settings = sailing_pdf.Settings(ocr='off')
    started = time.perf_counter()
    frames = []
    crop = visibility._Renders.crop

    def traced_crop(renders, box, scale, padding=0):
        result = crop(renders, box, scale, padding)
        if scale == 4:
            frames.append(dict(box=[box.x0, box.y0, box.x1, box.y1],
                size=list(result[0].size), sha256=hashlib.sha256(result[0].tobytes()).hexdigest()))
        return result
    visibility._Renders.crop = traced_crop
    with sailing_pdf.open(path, settings=settings) as document:
        page = document._load(job['page'] - 1)
        textpage = None
        try:
            before_pixels = pixels(page)
            prepared = _characters(page, settings)
            differential = visibility._differential
            visibility._differential = lambda *args: set()
            uniform_memo = {}
            try:
                visibility.filter_glyphs(page, prepared, settings, uniform_memo)
            finally:
                visibility._differential = differential
            memo = {}
            filtered, _ = visibility.filter_glyphs(page, prepared, settings, memo)
            after_pixels = pixels(page)
            uniform_removed = uniform_memo.get('native_occluded_indices', set())
            removed = memo.get('native_occluded_indices', set())
            additional = removed - uniform_removed
            proof_frames = frames[:]
            frames.clear()
            # A visible glyph on this same unmodified page must change pixels
            # when its object is inactive, validating the rendering control.
            control = next(g for g in prepared[0] if g.index not in removed and g.char.isalpha())
            textpage = page.get_textpage()
            obj = visibility.raw.FPDFText_GetTextObject(textpage.raw, control.index)
            left, right, bottom, top = (ctypes.c_double() for _ in range(4))
            if not visibility.raw.FPDFText_GetCharBox(textpage.raw, control.index, ctypes.byref(left),
                    ctypes.byref(right), ctypes.byref(bottom), ctypes.byref(top)):
                raise ValueError('control_box_failed')
            box = Box(*apply_rect(visible_matrix(page), (left.value, bottom.value, right.value, top.value)))
            control_removed = differential(visibility._Renders(page, settings), [(control, box, obj)])
            control_frames = frames[:]
            assert len(control_frames) == 3 and not control_removed
            assert control_frames[0]['sha256'] != control_frames[1]['sha256']
            assert control_frames[0]['sha256'] == control_frames[2]['sha256']
            assert before_pixels == after_pixels == pixels(page)
            original = {glyph.index: glyph for glyph in prepared[0]}
            assert all(glyph.char == original[glyph.index].char and glyph.bbox == original[glyph.index].bbox
                       for glyph in filtered)
        finally:
            if textpage is not None:
                textpage.close()
            page.close()
    assert runtime == hashes()
    assert hashlib.sha256(path.read_bytes()).hexdigest() == job['sha256']
    return dict(source=job['source'], page=job['page'], seconds=time.perf_counter() - started,
        uniform_removed=len(uniform_removed), differential_removed=len(additional),
        additional_glyphs=[dict(index=g.index, char=g.char, box=[g.x0, g.y0, g.x1, g.y1])
                           for g in prepared[0] if g.index in additional], work=memo['native_visibility_work'],
        differential_frames=proof_frames, visible_control_frames=control_frames,
        page_pixels_unchanged=True, input_sha256=job['sha256'], source_sha256=runtime)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--child', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.child:
        print(json.dumps(evaluate(json.loads(sys.stdin.buffer.read()))))
        return
    from sailing_pdf._process import run_bounded
    sources = {s['id']: s for s in json.loads((ROOT / 'docs/web-real-corpus.json').read_text())['sources']}
    runtime, reports = hashes(), []
    for source, number in [('nasa-geos', 8), ('nasa-geos', 9), ('tempo-paired-pdf', 21), ('ipcc-synthesis', 1)]:
        item = sources[source]
        job = dict(source=source, page=number, path=str(ROOT / '.venv/web-real-corpus' / item['filename']),
                   sha256=item['sha256'])
        code, data = run_bounded([sys.executable, str(Path(__file__).resolve()), '--child', '--output', str(args.output)],
                                json.dumps(job).encode(), timeout=60, memory_mb=512, max_bytes=1_000_000)
        if code:
            raise RuntimeError('differential_visibility_worker_failed')
        report = json.loads(data)
        assert report['source_sha256'] == runtime == hashes()
        reports.append(report)
        print(json.dumps({k: report[k] for k in ('source', 'page', 'uniform_removed', 'differential_removed', 'work')}), flush=True)
    args.output.write_text(json.dumps(dict(method=__doc__, cases=reports, source_sha256=runtime,
        limits=dict(cpu_affinity=1, memory_mb=512, worker_timeout=60),
        note='Uniform-only ablation disables the new probe in memory; original PDF inputs are unchanged. '
             'Crop hashes prove the rendering difference and restoration, not complete text accuracy.'), indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
