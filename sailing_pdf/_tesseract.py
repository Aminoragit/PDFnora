# SPDX-License-Identifier: Apache-2.0
"""Private, bounded-process Tesseract adapter for pip-installed native wheels."""
from __future__ import annotations

import argparse
import io
import json
import os
import struct
import sys
from contextlib import contextmanager
from pathlib import Path

HEADER = 'level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n'
MAX_REQUEST_HEADER = 64 * 1024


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


def _parser():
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
    parser.add_argument('--serve', action='store_true')
    parser.add_argument('--idle', type=float, default=60.0)
    return parser


def _variables(values):
    pairs = []
    for value in values:
        name, separator, setting = value.partition('=')
        if not separator:
            raise ValueError('ocr_variable_invalid')
        pairs.append((name, setting))
    return pairs


def _recognize(args, data, limit, engine, write):
    """TSV rows of every frame of the encoded image ``data``; returns the exit code.

    ``engine(backend, path, args)`` is a context manager yielding a configured API.
    """
    from PIL import Image
    tessdata = Path(__file__).with_name('tessdata')
    try:
        with Image.open(io.BytesIO(data)) as frames:
            count = _frame_count(frames, limit)
            backend = _backend()
            if backend is None:
                return 77
            with engine(backend, args.tessdata_dir or str(tessdata), args) as api:
                write(HEADER.encode())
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
                    write(result.encode('utf-8'))
        return 0
    except (OSError, ValueError, RuntimeError):
        sys.stderr.write('ocr_failed\n')
        return 1


@contextmanager
def _fresh(backend, path, args):
    """One API for one request, as the one-shot command line uses."""
    with backend.PyTessBaseAPI(path=path, lang=args.l, oem=args.oem, psm=args.psm) as api:
        for name, setting in _variables(args.c):
            if not api.SetVariable(name, setting):
                raise ValueError('ocr_variable_invalid')
        yield api


class _Models:
    """Initialized APIs kept between the requests of one serving process.

    Loading the language models is most of a one-shot call. Each request still
    sees the configuration a new API would have: segmentation mode is set per
    request, and a variable an earlier request changed is put back to its
    initial value before a request that does not set it. LSTM recognition
    (``--oem 1``, the only engine sailing_pdf requests) keeps no adaptive state
    between images.
    """

    def __init__(self, limit=3):
        self.entries, self.limit = {}, limit

    def __call__(self, backend, path, args):
        key = (path, args.l, args.oem)
        entry = self.entries.pop(key, None)
        if entry is None:
            while len(self.entries) >= self.limit:
                self.entries.pop(next(iter(self.entries)))[0].End()
            entry = (backend.PyTessBaseAPI(path=path, lang=args.l, oem=args.oem, psm=args.psm), {})
        self.entries[key] = entry  # least recently used first
        api, initial = entry
        requested = _variables(args.c)
        names = {name for name, _setting in requested}
        for name in [name for name in initial if name not in names]:
            if not api.SetVariable(name, initial.pop(name)):
                raise RuntimeError('ocr_variable_reset_failed')
        api.SetPageSegMode(args.psm)
        for name, setting in requested:
            if name not in initial:
                value = api.GetVariableAsString(name)
                if value is None:
                    raise ValueError('ocr_variable_invalid')
                initial[name] = value
            if not api.SetVariable(name, setting):
                raise ValueError('ocr_variable_invalid')
        return _Borrowed(api)

    def close(self):
        for api, _initial in self.entries.values():
            api.End()
        self.entries.clear()


class _Borrowed:
    def __init__(self, api):
        self.api = api

    def __enter__(self):
        return self.api

    def __exit__(self, *_exc):
        return False


def _read_exactly(stream, size):
    chunks, remaining = [], size
    while remaining:
        chunk = stream.read(remaining)
        if not chunk:
            return None
        chunks.append(chunk)
        remaining -= len(chunk)
    return b''.join(chunks)


def serve(idle_seconds=60.0):
    """Answer framed requests on stdin until EOF, a failed request or idleness.

    Request: u32 length, JSON ``{"argv": [...], "limit": pixels, "size": n}``, then
    n image bytes. Reply: i32 exit code, u64 length, the bytes the one-shot
    command would write. A request that does not succeed ends the process, so
    the next request starts from a new one.
    """
    import threading
    import time

    os.environ['OMP_THREAD_LIMIT'] = os.environ['OMP_NUM_THREADS'] = '1'
    stdin, stdout = sys.stdin.buffer, sys.stdout.buffer
    models = _Models()
    state = {'busy': False, 'last': time.monotonic()}

    def watchdog():
        # Pipes cannot be polled on Windows; a quiet parent is noticed by the clock.
        while True:
            time.sleep(max(0.05, min(5.0, idle_seconds / 4)))
            if not state['busy'] and time.monotonic() - state['last'] > idle_seconds:
                os._exit(0)

    threading.Thread(target=watchdog, daemon=True).start()
    while True:
        head = _read_exactly(stdin, 4)
        if head is None:
            break
        state['busy'] = True
        (length,) = struct.unpack('<I', head)
        if length > MAX_REQUEST_HEADER:
            return 1
        try:
            request = json.loads(_read_exactly(stdin, length) or b'')
            argv, limit, size = request['argv'], int(request['limit']), int(request['size'])
            if not isinstance(argv, list) or not all(isinstance(value, str) for value in argv) or size < 0:
                return 1
        except (TypeError, KeyError, ValueError):
            return 1
        data = _read_exactly(stdin, size)
        if data is None:
            return 1
        output = io.BytesIO()
        try:
            args = _parser().parse_args(argv)
        except SystemExit as error:  # argparse rejected the arguments, as on the command line
            code = error.code if isinstance(error.code, int) else 2
        else:
            code = 2 if args.version or args.serve else _recognize(args, data, limit, models, output.write)
        result = output.getvalue()
        stdout.write(struct.pack('<iQ', code, len(result)))
        stdout.write(result)
        stdout.flush()
        state['busy'], state['last'] = False, time.monotonic()
        if code:
            break
    models.close()
    return 0


def main(argv=None):
    args = _parser().parse_args(argv)
    os.environ['OMP_THREAD_LIMIT'] = os.environ['OMP_NUM_THREADS'] = '1'
    if args.serve:
        return serve(args.idle)
    if args.version:
        backend = _backend()
        if backend is None:
            return 77
        print(backend.tesseract_version())
        return 0
    try:
        limit = int(os.environ.get('SAILING_PDF_OCR_PIXEL_LIMIT', '8000000'))
        data = sys.stdin.buffer.read()
    except (OSError, ValueError):
        sys.stderr.write('ocr_failed\n')
        return 1
    return _recognize(args, data, limit, _fresh, sys.stdout.buffer.write)


if __name__ == '__main__':
    raise SystemExit(main())
