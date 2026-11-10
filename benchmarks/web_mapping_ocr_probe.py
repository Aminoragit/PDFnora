# SPDX-License-Identifier: Apache-2.0
"""Probe original slide pixels for interior-capital native font mapping errors.

Diagnostic only: no replacement is applied to extraction. OCR sees unchanged
published pixels and never the PPTX reference or a correction dictionary.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import re
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def probe(number):
    import psutil
    from PIL import Image, ImageOps
    import sailing_pdf
    from sailing_pdf import _ocr_runtime
    from sailing_pdf._process import run_bounded
    psutil.Process().cpu_affinity([psutil.Process().cpu_affinity()[0]])
    manifest = json.loads((ROOT / 'docs/web-real-corpus.json').read_text(encoding='utf-8'))
    source = next(source for source in manifest['sources'] if source['id'] == 'tempo-paired-pdf')
    path = ROOT / '.venv/web-real-corpus' / source['filename']
    if hashlib.sha256(path.read_bytes()).hexdigest() != source['sha256']:
        raise ValueError('source_hash_changed')
    settings = sailing_pdf.Settings(ocr_languages='eng')
    frames, cases, pixels = [], [], 0
    try:
        with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr='off')) as document:
            page = document[number - 1]
            candidates = [word for word in page.get_text('words') if re.search('[a-z][A-Z][a-z]', word[4])]
            with page.get_pixmap(dpi=216) as pixmap, pixmap.to_pil() as rgb, rgb.convert('L') as image:
                if image.width * image.height > 8_000_000:
                    raise ValueError('probe_pixel_limit')
                for x0, y0, x1, y1, text, *_ in candidates[:32]:
                    bounds = (max(0, math.floor((x0 - 1) * 3)), max(0, math.floor((y0 - 1) * 3)),
                              min(image.width, math.ceil((x1 + 1) * 3)),
                              min(image.height, math.ceil((y1 + 1) * 3)))
                    size = ((bounds[2] - bounds[0]) * 2, (bounds[3] - bounds[1]) * 2)
                    cost = (size[0] + 20) * (size[1] + 20) * 2
                    if pixels + cost > 8_000_000:
                        break
                    pixels += cost
                    with image.crop(bounds) as crop:
                        for mode in (Image.Resampling.BICUBIC, Image.Resampling.BILINEAR):
                            with crop.resize(size, mode) as resized:
                                frames.append(ImageOps.expand(resized, border=10, fill=255))
                    cases.append(dict(native=text, box=[x0, y0, x1, y1]))
        if not frames:
            return dict(page=number, candidates=[])
        with io.BytesIO() as stream:
            frames[0].save(stream, format='TIFF', save_all=True, append_images=frames[1:], compression='tiff_lzw')
            payload = stream.getvalue()
        command = [*_ocr_runtime.command(settings), 'stdin', 'stdout', '-l', 'eng', '--psm', '7',
                   '--tessdata-dir', str(_ocr_runtime.TESSDATA), '-c', 'tessedit_create_tsv=1']
        code, data = run_bounded(command, payload, timeout=20, max_bytes=500000)
        if code:
            raise RuntimeError('probe_ocr_failed')
        rows = {}
        for row in csv.DictReader(io.StringIO(data.decode('utf-8-sig')), delimiter='\t', quoting=csv.QUOTE_NONE):
            if row.get('level') == '5' and row.get('text', '').strip():
                rows.setdefault(int(row['page_num']) - 1, []).append(row)
        for index, case in enumerate(cases):
            case['variants'] = [[dict(text=row['text'], confidence=float(row['conf']))
                                 for row in rows.get(index * 2 + variant, [])] for variant in range(2)]
        return dict(page=number, frames=len(frames), pixels=pixels, candidates=cases)
    finally:
        for frame in frames:
            frame.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--page', type=int, help=argparse.SUPPRESS)
    parser.add_argument('--output', type=Path, default=ROOT / 'docs/web-real-mapping-ocr-probe.json')
    args = parser.parse_args()
    if args.page:
        print(json.dumps(probe(args.page)))
        return
    from sailing_pdf._process import run_bounded
    reports = []
    for page in (17, 19, 22, 23):
        started = time.monotonic()
        code, data = run_bounded([sys.executable, str(Path(__file__).resolve()), '--page', str(page)],
            b'', timeout=45, memory_mb=512, max_bytes=500000)
        if code:
            raise RuntimeError('probe_worker_failed')
        report = json.loads(data)
        report['seconds'] = time.monotonic() - started
        reports.append(report)
        print(json.dumps(report), flush=True)
    args.output.write_text(json.dumps(dict(method=__doc__, cases=reports,
        input_sha256=hashlib.sha256((ROOT / '.venv/web-real-corpus/tempo-paired.pdf').read_bytes()).hexdigest()),
        indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
