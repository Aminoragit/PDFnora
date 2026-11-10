# SPDX-License-Identifier: Apache-2.0
"""OCR admission fault injection; no synthetic PDF or recognition reference."""
from __future__ import annotations

import io
import sys
from types import SimpleNamespace

import pytest
from PIL import Image

from sailing_pdf import _tesseract


class MetadataFrames:
    def __init__(self, count, size=(10, 10)):
        self.count, self.size, self.seeks = count, size, []

    @property
    def n_frames(self):
        pytest.fail('unbounded frame counting requested')

    @property
    def width(self):
        return self.size[0]

    @property
    def height(self):
        return self.size[1]

    def seek(self, index):
        self.seeks.append(index)
        if index >= self.count:
            raise EOFError

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass


@pytest.mark.parametrize(('count', 'size', 'limit', 'error', 'seeks'), [
    (1, (10, 10), 100, None, [0, 1, 0]),
    (64, (1, 1), 64, None, [*range(65), 0]),
    (10**9, (1, 1), 10**9, 'ocr_frame_limit', list(range(65))),
    (2, (10, 10), 199, 'ocr_pixel_limit', [0, 1]),
    (1, (100000, 100000), 8000000, 'ocr_pixel_limit', [0]),
    (1, (10, 10), 0, 'ocr_pixel_limit', []),
])
def test_frame_admission_bounds_metadata_before_decoding(count, size, limit, error, seeks):
    frames = MetadataFrames(count, size)
    if error:
        with pytest.raises(ValueError, match=error):
            _tesseract._frame_count(frames, limit)
    else:
        assert _tesseract._frame_count(frames, limit) == count
    assert frames.seeks == seeks


@pytest.mark.parametrize(('count', 'limit'), [(1, 99), (2, 199), (1, 0)])
def test_over_budget_frames_are_rejected_before_model_initialization(count, limit, monkeypatch, capsys):
    frames = MetadataFrames(count)
    monkeypatch.setattr(Image, 'open', lambda *_: frames)
    monkeypatch.setattr(sys, 'stdin', SimpleNamespace(buffer=io.BytesIO(b'original-input-placeholder')))
    monkeypatch.setenv('SAILING_PDF_OCR_PIXEL_LIMIT', str(limit))
    initialized = []

    def api(**kwargs):
        initialized.append(kwargs)
        raise RuntimeError('must not initialize')

    monkeypatch.setitem(sys.modules, 'tesserocr', SimpleNamespace(PyTessBaseAPI=api))
    assert _tesseract.main(['stdin', 'stdout']) == 1
    captured = capsys.readouterr()
    assert not initialized
    assert captured.out == '' and captured.err == 'ocr_failed\n'


@pytest.mark.parametrize('overflow', [False, True])
def test_original_scan_tiff_preflight_resets_frames_and_initializes_only_once(overflow, monkeypatch):
    """Real Pillow decoding with a stub engine; this is not recognition accuracy."""
    import hashlib
    import sailing_pdf
    from test_web_real import real_pdf

    with sailing_pdf.open(real_pdf('nist-handbook'), settings=sailing_pdf.Settings(ocr='off')) as document:
        native = document._load(40)
        try:
            bitmap = native.render(scale=.5, grayscale=True)
            try:
                with bitmap.to_pil().copy() as source:
                    frames = [source.crop((20, 50, 180, 110)), source.crop((30, 120, 160, 170))]
            finally:
                bitmap.close()
        finally:
            native.close()
    try:
        expected = [hashlib.sha256(frame.tobytes()).hexdigest() for frame in frames]
        pixels = sum(frame.width*frame.height for frame in frames)
        with io.BytesIO() as stream:
            frames[0].save(stream, format='TIFF', save_all=True, append_images=frames[1:], compression='tiff_lzw')
            payload = stream.getvalue()
    finally:
        for frame in frames:
            frame.close()
    initialized, seen, indices = [], [], []

    class API:
        def __init__(self, **kwargs):
            initialized.append(kwargs)

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def SetImageBytes(self, raw, width, height, channels, stride):
            assert len(raw) == width*height and channels == 1 and stride == width
            seen.append(hashlib.sha256(raw).hexdigest())

        def SetSourceResolution(self, dpi):
            assert dpi == 300

        def GetTSVText(self, index):
            indices.append(index)
            return ''

    output, errors = io.BytesIO(), io.StringIO()
    monkeypatch.setattr(sys, 'stdin', SimpleNamespace(buffer=io.BytesIO(payload)))
    monkeypatch.setattr(sys, 'stdout', SimpleNamespace(buffer=output))
    monkeypatch.setattr(sys, 'stderr', errors)
    monkeypatch.setenv('SAILING_PDF_OCR_PIXEL_LIMIT', str(pixels-1 if overflow else pixels))
    monkeypatch.setitem(sys.modules, 'tesserocr', SimpleNamespace(PyTessBaseAPI=API))
    assert _tesseract.main(['stdin', 'stdout']) == (1 if overflow else 0)
    assert len(initialized) == (0 if overflow else 1)
    assert seen == ([] if overflow else expected)
    assert indices == ([] if overflow else [0, 1])
    assert output.getvalue() == (b'' if overflow else _tesseract.HEADER.encode())
    assert errors.getvalue() == ('ocr_failed\n' if overflow else '')
