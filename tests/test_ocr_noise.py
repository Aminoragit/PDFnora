# SPDX-License-Identifier: Apache-2.0
"""Noise rejection requires shape/mask evidence, including negative controls."""
import hashlib

import sailing_pdf
from sailing_pdf import Box
from sailing_pdf.paper_columnfix import TextLine, Word, _PyGlyph
from sailing_pdf._ocr_noise import rejected, without_words
from cache_files import cached


def word(text, box, confidence=20):
    item = Word(text, Box(*box))
    item.__dict__['confidence'] = confidence
    return item


def line(*words):
    item = TextLine(' '.join(w.text for w in words), Box(0, 0, 400, 40))
    item.__dict__['words'] = tuple(words)
    return item


def test_stripes_do_not_delete_adjacent_words_or_table_separators():
    bars = [word('|', (x, 0, x + 1, 10)) for x in (0, 8, 16)]
    label = word('ra', (24, 0, 35, 10))
    source = line(*bars, label)
    removed = rejected([source])
    assert set(removed) == {id(w) for w in bars}
    assert without_words([source], removed)[0].words == (label,)
    assert not rejected([line(bars[0], label, bars[1])])


def test_mask_union_does_not_double_count_overlapping_glyphs():
    item = word('texture', (0, 0, 10, 10))
    half = [_PyGlyph(k, 'a', 0, 0, 5, 10, True) for k in range(3)]
    assert not rejected([line(item)], half)
    full = [*half, _PyGlyph(4, 'b', 5, 0, 10, 10, True)]
    assert rejected([line(item)], full) == {id(item): 'native_mask'}
    assert not rejected([line(item)], full, masked=False)


def test_language_and_low_confidence_do_not_reject_real_words():
    words = [word('한글', (0, 0, 20, 10), 0), word('Hello', (30, 0, 60, 10), 0)]
    assert not rejected([line(*words)])


def test_flat_texture_and_tall_false_ellipsis_keep_genuine_dots():
    flat = word('xc', (0, 0, 120, 10))
    false = word('…', (130, 0, 165, 25), 0)
    dots = word('...', (180, 10, 196, 14), 0)
    sign = word('+', (205, 10, 225, 11), 0)
    assert rejected([line(flat, false, dots, sign)]) == {
        id(flat): 'geometry', id(false): 'punctuation_shape'}


def test_mask_work_budget_keeps_uncertain_words(monkeypatch):
    from sailing_pdf import _ocr_noise
    monkeypatch.setattr(_ocr_noise, 'MAX_OVERLAP_WORK', 0)
    item = word('word', (0, 0, 10, 10))
    glyph = _PyGlyph(0, 'x', 0, 0, 10, 10, True)
    assert not rejected([line(item)], [glyph])


def test_published_tempo_title_stays_separate_from_banner_texture():
    path = cached('web-real-corpus', 'tempo-paired.pdf')
    assert hashlib.sha256(path.read_bytes()).hexdigest() == (
        '628567964c4cec8c36fc1fe2a9d10de6321b9a7dbaffd9563bdea7a03caccee7')
    with sailing_pdf.open(path) as document:
        result = document[6].extract()
    assert 'TEMPO footprint (GEO at 100º W)' in [block.content for block in result.blocks]
