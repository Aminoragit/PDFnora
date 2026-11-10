# SPDX-License-Identifier: Apache-2.0
"""Deadline/resource fault injection; no PDF, pixels or OCR process is created."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from PIL import ImageOps

from sailing_pdf import Settings, Box, Word, TextLine, _ocr_refine, _ocr_regions, _ocr_axes


@pytest.mark.parametrize('case', [
    'word_entry', 'word_next_crop', 'word_before_encode',
    'context_entry', 'context_next_line', 'region_next_crop', 'axis_before_encode',
])
def test_deadline_stops_preparation_and_releases_owned_buffers(monkeypatch, case):
    clock = {'now': 2 if case.endswith('_entry') else 0}
    resources, frames, crops = [], [], []

    class Buffer:
        def __init__(self, width=400, height=200, *, root=False):
            self._width, self._height, self.root = width, height, root
            self.closed = False
            resources.append(self)

        @property
        def width(self):
            if self.root and case.endswith('_entry'):
                pytest.fail('expired call accessed image dimensions')
            return self._width

        @property
        def height(self):
            if self.root and case.endswith('_entry'):
                pytest.fail('expired call accessed image dimensions')
            return self._height

        def __enter__(self):
            assert not self.closed
            return self

        def __exit__(self, *_):
            self.close()

        def close(self):
            self.closed = True

        def crop(self, bounds):
            assert self.root and not self.closed
            crops.append(bounds)
            return Buffer(bounds[2]-bounds[0], bounds[3]-bounds[1])

        def resize(self, size, *_):
            assert not self.closed
            return Buffer(*size)

        def rotate(self, *_a, **_k):
            assert not self.closed
            return Buffer(self.height, self.width)

        def save(self, *_a, **_k):
            pytest.fail('expired preparation reached TIFF compression')

    def expand(image, border, **_):
        assert not image.closed
        frame = Buffer(image.width+border*2, image.height+border*2)
        frames.append(frame)
        expire_at = {'word_next_crop': 1, 'word_before_encode': 1,
                     'context_next_line': 2, 'region_next_crop': 1}.get(case)
        if len(frames) == expire_at:
            clock['now'] = 2
        return frame

    for module in (_ocr_refine, _ocr_regions, _ocr_axes):
        monkeypatch.setattr(module, 'time', SimpleNamespace(monotonic=lambda: clock['now']))
    monkeypatch.setattr(ImageOps, 'expand', expand)
    image, settings = Buffer(root=True), Settings(ocr_languages='eng', ocr_dpi=72)

    def line(y):
        words = [Word('torces', Box(10, y, 40, y+10)), Word('sample', Box(60, y, 100, y+10))]
        for word in words:
            word.__dict__['confidence'] = 60
        result = TextLine('torces sample', Box(10, y, 100, y+10))
        result.__dict__['words'] = tuple(words)
        return result

    lines = [line(20), line(60)]
    run = lambda *_a, **_k: pytest.fail('expired preparation started OCR')
    common = dict(run=run, settings=settings, env={}, deadline=1)
    command, usage = ['unused', '--psm', '6'], {}
    if case.startswith('word_'):
        if case == 'word_before_encode':
            lines[0].__dict__['words'] = lines[0].words[:1]
            lines = lines[:1]
        result, warnings = _ocr_refine.refine_words(image, lines, (400, 200), command,
                                                   low_resolution=True, **common)
        assert result is lines and warnings == ('ocr_refinement_timeout',)
    elif case.startswith('context_'):
        proposals = {id(current.words[0]): 'forces' for current in lines}
        result, warnings = _ocr_regions._context_retries(image, lines, proposals, (400, 200), command,
            frame_budget=64, pixel_budget=8000000, usage=usage, **common)
        assert result == {} and warnings == ('ocr_region_timeout',)
        assert usage['frames'] == len(frames)
    elif case == 'region_next_crop':
        targets = [('cell', current.bbox, list(current.words), None) for current in lines]
        monkeypatch.setattr(_ocr_regions, '_targets', lambda *_a, **_k: targets)
        result, warnings = _ocr_regions.refine_regions(image, lines, (400, 200), [], command,
                                                      usage=usage, **common)
        assert result is lines and warnings == ('ocr_region_timeout',)
        assert usage['frames'] == len(frames)
    else:
        monkeypatch.setattr(_ocr_axes, '_vertical', lambda *_a, **_k: (0, 0, 20, 60))
        monkeypatch.setattr(_ocr_axes, '_probe', lambda *_a, **_k: True)
        normalized = []

        def normalize(_image):
            normalized.append(1)
            if len(normalized) == 2:
                clock['now'] = 2
                return None
            return Buffer(20, 10), [], None

        monkeypatch.setattr(_ocr_axes, '_normalize', normalize)
        result, warnings = _ocr_axes.refine_axes(image, lines, (400, 200), [(0, 0, 100, 40)],
                                               command, memo=usage, **common)
        assert result is lines and warnings == ('ocr_axis_timeout',)
        assert usage['ocr_axis_work']['frames'] == len(frames)
    expected = {'word_entry': (0, 0), 'word_next_crop': (1, 1), 'word_before_encode': (1, 1),
                'context_entry': (0, 0), 'context_next_line': (1, 2),
                'region_next_crop': (2, 1), 'axis_before_encode': (1, 2)}
    assert (len(crops), len(frames)) == expected[case]
    assert all(resource.closed for resource in resources if resource is not image)
    assert not image.closed
