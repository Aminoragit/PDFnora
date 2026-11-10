# SPDX-License-Identifier: Apache-2.0
"""Region retries must fix pixels without inventing text or changing line order."""
from __future__ import annotations

import io
import time

import pytest
from PIL import Image

from sailing_pdf import Box, Settings, TextLine, Word
from sailing_pdf._ocr_regions import _one_edit, refine_regions


def word(text, box, confidence):
    result = Word(text, Box(*box))
    result.__dict__['confidence'] = confidence
    return result


def line(words):
    result = TextLine(' '.join(w.text for w in words), Box(0, 0, 200, 30))
    result.__dict__['words'] = tuple(words)
    return result


def response(text, score=96, page=1):
    return ('level\tpage_num\tblock_num\tpar_num\tline_num\tleft\ttop\twidth\theight\tconf\ttext\n'
            f'5\t{page}\t1\t1\t1\t12\t12\t30\t10\t{score}\t{text}\n').encode()


@pytest.mark.parametrize('first,second,expected', [
    (('A1', 88), ('A1', 80), 'A1'),
    (('A1', 99), ('A7', 99), 'Al'),
    (('A7', 99), ('A7', 99), 'Al'),
    (('A1', 84), ('A1', 80), 'Al'),
    (('A1', 99), ('A1', 74), 'Al'),
    (('B1', 99), ('B1', 99), 'Al'),
])
def test_table_code_repair_needs_peer_format_two_crops_and_confidence(first, second, expected):
    original = word('Al', (20, 50, 40, 70), 56)
    lines = [line([word('Code', (20, 10, 60, 30), 96)]), line([original]),
             line([word('B2', (20, 90, 40, 110), 96)]), line([word('C3', (20, 130, 40, 150), 96)])]
    groups = [[(0, row * 40, 100, (row + 1) * 40) for row in range(4)]]
    def recognition(_command, payload, **_kwargs):
        with Image.open(io.BytesIO(payload)) as frames:
            assert frames.n_frames == 2
        return 0, response(*first) + response(*second, page=2).split(b'\n', 1)[1]
    with Image.new('L', (200, 180), 255) as image:
        revised, _warnings = refine_regions(image, lines, image.size, groups, ['tesseract', '--psm', '6'],
            run=recognition, settings=Settings(ocr_languages='eng'), env={}, deadline=time.monotonic() + 2)
    assert [w.text for current in revised for w in current.words] == ['Code', expected, 'B2', 'C3']
    assert original.text == 'Al'


def test_table_code_repair_does_not_infer_a_format_from_one_peer():
    lines = [line([word('Al', (20, 10, 40, 30), 56)]), line([word('B2', (20, 50, 40, 70), 96)])]
    groups = [[(0, row * 40, 100, (row + 1) * 40) for row in range(2)]]
    with Image.new('L', (200, 100), 255) as image:
        revised, warnings = refine_regions(image, lines, image.size, groups, ['tesseract', '--psm', '6'],
            run=lambda *a, **k: pytest.fail('format guessed from one peer'),
            settings=Settings(ocr_languages='eng'), env={}, deadline=time.monotonic() + 2)
    assert revised is lines and not warnings


@pytest.mark.parametrize('source,retry,score,expected', [
    ('torces', 'forces', 96, 'forces'),
    ('equatio:', 'equation:', 96, 'equation:'),
    ('torces', 'forces', 92, 'torces'),
    ('torces', 'forces', 91, 'torces'),
    ('order,', 'order.', 99, 'order,'),
    ('sample', 'unrelated', 99, 'sample'),
])
def test_low_resolution_retries_preserve_original_boxes_and_surrounding_line(source, retry, score, expected):
    original = word(source, (30, 5, 70, 20), 90)
    source_line = line([word('Before', (2, 5, 25, 20), 99), original,
                        word('after', (85, 5, 110, 20), 99)])
    calls = []
    def run(command, payload, **kwargs):
        with Image.open(io.BytesIO(payload)) as frames:
            assert frames.n_frames == 2
        calls.append(kwargs['timeout'])
        return 0, response(retry, score)
    with Image.new('L', (400, 200), 255) as image:
        result, warnings = refine_regions(image, [source_line], (200, 100), [], ['tesseract', '--psm', '6'],
            run=run, settings=Settings(), env={}, deadline=time.monotonic() + 2, low_resolution=True)
    words = [w for row in result for w in row.words]
    assert [w.text for w in words] == ['Before', expected, 'after']
    assert len(result) == 1 and words[1].bbox == original.bbox
    assert original.text == source and 0 < calls[0] <= 2
    assert bool(warnings) == (source != expected)


@pytest.mark.parametrize('source,retry,score,expected', [
    ('7분', '구분', 96, '구분'),
    ('단계', '1단계', 96, '1단계'),
    ('단계', '7무관', 96, '단계'),
    ('2338', '2339', 99, '2338'),
    ('1단계', '2단계', 93, '1단계'),
])
def test_grid_label_retries_require_script_evidence_and_protect_numeric_fields(source, retry, score, expected):
    original = word(source, (20, 6, 45, 20), 80)
    with Image.new('L', (400, 200), 255) as image:
        result, _ = refine_regions(image, [line([original])], (200, 100), [[(0, 0, 80, 30)]],
            ['tesseract', '--psm', '6'], run=lambda *a, **k: (0, response(retry, score)),
            settings=Settings(ocr_languages='kor+eng'), env={}, deadline=time.monotonic() + 2)
    words = [w for row in result for w in row.words]
    assert [w.text for w in words] == [expected]
    assert all(0 <= w.bbox.x0 < w.bbox.x1 < 80 and 0 <= w.bbox.y0 < w.bbox.y1 < 30 for w in words)


@pytest.mark.parametrize('reason', ['timeout', 'pixels', 'process', 'malformed'])
def test_region_failure_retains_all_original_words(reason):
    lines = [line([word('torces', (30, 5, 70, 20), 90)])]
    def run(*args, **kwargs):
        if reason == 'process':
            raise TimeoutError
        if reason == 'malformed':
            return 0, b'level\tpage_num\n5\tinvalid\n'
        pytest.fail('budget was exhausted')
    with Image.new('L', (400, 200), 255) as image:
        result, _ = refine_regions(image, lines, (200, 100), [], ['tesseract', '--psm', '6'],
            run=run, settings=Settings(max_ocr_pixels=1 if reason == 'pixels' else 8_000_000),
            env={}, deadline=time.monotonic() + (-1 if reason == 'timeout' else 2), low_resolution=True)
    assert result == lines


def test_region_batch_limit_and_high_confidence_negative_controls():
    lines = [line([word('sample', (30, 5, 70, 20), 90)]) for _ in range(70)]
    def run(command, payload, **kwargs):
        with Image.open(io.BytesIO(payload)) as frames:
            assert frames.n_frames == 64
        return 0, b'level\tpage_num\n'
    with Image.new('L', (400, 200), 255) as image:
        result, warnings = refine_regions(image, lines, (200, 100), [], ['tesseract', '--psm', '6'],
            run=run, settings=Settings(), env={}, deadline=time.monotonic() + 2, low_resolution=True)
        assert result == lines and warnings == ('ocr_region_limit_exceeded',)
        stable = [line([word('CPU', (2, 5, 20, 20), 80), word('sample', (30, 5, 70, 20), 96)])]
        result, warnings = refine_regions(image, stable, (200, 100), [], ['tesseract', '--psm', '6'],
            run=lambda *a, **k: pytest.fail('unexpected retry'), settings=Settings(),
            env={}, deadline=time.monotonic() + 2, low_resolution=True)
        assert result == stable and not warnings


@pytest.mark.parametrize('agree,retry_score,expected', [(True, 93.5, 'forces'), (False, 93.5, 'torces'),
                                                       (True, 92.5, 'torces')])
def test_two_resampling_variants_can_support_a_small_confidence_gain(agree, retry_score, expected):
    original = word('torces', (30, 5, 70, 20), 92)
    def run(*args, **kwargs):
        return 0, response('forces', retry_score) + response('forces' if agree else 'torces', 85, page=2).split(b'\n', 1)[1]
    with Image.new('L', (400, 200), 255) as image:
        result, _ = refine_regions(image, [line([original])], (200, 100), [], ['tesseract', '--psm', '6'],
            run=run, settings=Settings(), env={}, deadline=time.monotonic() + 2, low_resolution=True)
    assert result[0].words[0].text == expected
    assert result[0].words[0].bbox == original.bbox


@pytest.mark.parametrize('confidence,expected', [(30, '1단계'), (60, 'dal')])
def test_latin_looking_korean_cell_needs_strong_pixel_evidence(confidence, expected):
    original = word('dal', (20, 6, 45, 20), confidence)
    with Image.new('L', (400, 200), 255) as image:
        result, _ = refine_regions(image, [line([original])], (200, 100), [[(0, 0, 80, 30)]],
            ['tesseract', '--psm', '6'], run=lambda *a, **k: (0, response('1단계', 93)),
            settings=Settings(), env={}, deadline=time.monotonic() + 2)
    assert ''.join(w.text for row in result for w in row.words) == expected


def test_one_edit_does_not_drop_punctuation_or_change_multiple_letters():
    assert _one_edit('equatio:', 'equation:')
    assert not _one_edit('force,', 'forces')
    assert not _one_edit('sample', 'simplex')
