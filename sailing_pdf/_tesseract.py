# SPDX-License-Identifier: Apache-2.0
"""Private, bounded-process Tesseract adapter for pip-installed native wheels."""
from __future__ import annotations

import argparse
import io
import os
import sys
from pathlib import Path

HEADER = 'level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n'


def _frame_count(frames, pixel_limit):
    """Inspect at most 65 headers, before decoding pixels or loading models.

    TIFF's n_frames walks the entire directory chain. Admission must stop at
    the first excess frame, and reject a late pixel overflow before any OCR.
    """
    if pixel_limit <= 0:
        raise ValueError('ocr_pixel_limit')
    pixels = 0
    for index in range(65):
        try:
            frames.seek(index)
        except EOFError:
            if not index:
                raise ValueError('ocr_frame_limit') from None
            frames.seek(0)
            return index
        if index == 64:
            raise ValueError('ocr_frame_limit')
        pixels += frames.width * frames.height
        if pixels > pixel_limit:
            raise ValueError('ocr_pixel_limit')
    raise ValueError('ocr_frame_limit')  # Defensive: never accept an unbounded chain.


def _backend():
    try:
        import tesserocr
        return tesserocr
    except (ImportError, OSError):
        sys.stderr.write('ocr_backend_unavailable\n')
        return None


def main(argv=None):
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument('input', nargs='?', choices=('stdin',))
    parser.add_argument('output', nargs='?', choices=('stdout',))
    parser.add_argument('-l', default='kor+eng')
    parser.add_argument('--oem', type=int, default=1)
    parser.add_argument('--psm', type=int, default=6)
    parser.add_argument('--dpi', type=int, default=300)
    parser.add_argument('--tessdata-dir')
    parser.add_argument('-c', action='append', default=[])
    parser.add_argument('--version', action='store_true')
    args = parser.parse_args(argv)
    os.environ['OMP_THREAD_LIMIT'] = os.environ['OMP_NUM_THREADS'] = '1'
    if args.version:
        backend = _backend()
        if backend is None:
            return 77
        print(backend.tesseract_version())
        return 0
    from PIL import Image
    tessdata = Path(__file__).with_name('tessdata')
    try:
        limit = int(os.environ.get('SAILING_PDF_OCR_PIXEL_LIMIT', '8000000'))
        with Image.open(io.BytesIO(sys.stdin.buffer.read())) as frames:
            count = _frame_count(frames, limit)
            backend = _backend()
            if backend is None:
                return 77
            with backend.PyTessBaseAPI(path=args.tessdata_dir or str(tessdata),
                    lang=args.l, oem=args.oem, psm=args.psm) as api:
                for value in args.c:
                    name, setting = value.split('=', 1)
                    if not api.SetVariable(name, setting):
                        raise ValueError('ocr_variable_invalid')
                sys.stdout.buffer.write(HEADER.encode())
                pixels = 0
                for index in range(count):
                    frames.seek(index)
                    pixels += frames.width * frames.height
                    if pixels > limit:
                        raise ValueError('ocr_pixel_limit')
                    with frames.convert('L') as image:
                        raw = image.tobytes()
                        api.SetImageBytes(raw, image.width, image.height, 1, image.width)
                        api.SetSourceResolution(args.dpi)
                        result = api.GetTSVText(index)
                    # Tesseract's API returns rows; the CLI adds this header.
                    if result.startswith('level\t'):
                        result = result.split('\n', 1)[1]
                    sys.stdout.buffer.write(result.encode('utf-8'))
        return 0
    except (OSError, ValueError, RuntimeError):
        sys.stderr.write('ocr_failed\n')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
