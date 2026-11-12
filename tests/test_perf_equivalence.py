# SPDX-License-Identifier: Apache-2.0
"""Speed-ups that must not change results: each is compared with the code it replaced.

The reference functions below are verbatim copies of the replaced code (git 3983b65).
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import math
import random
from pathlib import Path

import pytest

import sailing_pdf
from sailing_pdf import _native_visibility, _reading_order, tables
from sailing_pdf._engine import pdfium_raw as raw
from sailing_pdf._native_text_clusters import SharedGlyphs
from sailing_pdf.paper_columnfix import Box, Glyph, _characters, apply_rect, multiply, page_size, visible_matrix
from cache_files import cached

ROOT = Path(__file__).resolve().parents[1]


def real_pdf(identifier):
    sources = [item for manifest in ('web-real-corpus.json', 'web-real-forms-corpus.json',
                                     'web-real-two-column-corpus.json')
               for item in json.loads((ROOT / 'docs' / manifest).read_text(encoding='utf-8'))['sources']]
    source = next(item for item in sources if item['id'] == identifier)
    path = cached('web-real-corpus', source['filename'])
    assert hashlib.sha256(path.read_bytes()).hexdigest() == source['sha256']
    return path


def reference_clean_nearby(glyphs, clusters=None):
    cells, kept, duplicates, overlap = {}, [], 0, False
    budget = _reading_order.MAX_GLYPH_COMPARISONS
    for glyph in glyphs:
        x, y = round(glyph.x0), round(glyph.y0)
        buckets = [cells.get((x + dx, y + dy), ())
                   for dx in (-1, 0, 1) for dy in (-1, 0, 1)]
        budget -= sum(len(bucket) for bucket in buckets)
        if budget < 0:
            return glyphs, 0, True
        near = [other for bucket in buckets for other in bucket]
        duplicate = False
        for other in near:
            if max(abs(glyph.x0 - other.x0), abs(glyph.y0 - other.y0),
                   abs(glyph.x1 - other.x1), abs(glyph.y1 - other.y1)) <= 0.3:
                cluster = clusters(glyph, other) if clusters is not None else 0
                if cluster:
                    if cluster == 1:
                        overlap = True
                    continue
                if glyph.char == other.char:
                    duplicate = True
                    break
                overlap = True
        if duplicate:
            duplicates += 1
        else:
            kept.append(glyph)
            cell = cells.setdefault((x, y), [])
            if len(cell) < 16:
                cell.append(glyph)
            else:
                overlap = True
    return kept, duplicates, overlap


def assert_same_clean(reference, result, glyphs):
    assert (reference[0] is glyphs) == (result[0] is glyphs)
    assert len(reference[0]) == len(result[0]) and all(a is b for a, b in zip(reference[0], result[0]))
    assert reference[1:] == result[1:]


@pytest.mark.parametrize(('source', 'index'), [('ipcc-synthesis', 21), ('ipcc-synthesis', 70), ('dino-iccv2021', 2)])
def test_clean_nearby_matches_the_replaced_code_on_published_pages(source, index):
    settings = sailing_pdf.Settings(ocr='off')
    with sailing_pdf.open(real_pdf(source), settings=settings) as document:
        page = document._load(index)
        try:
            prepared = _characters(page, settings)
            glyphs, chars = prepared
            metadata = getattr(prepared, 'cluster_metadata', None)
            with SharedGlyphs(page, chars, metadata=metadata) as clusters:
                reference = reference_clean_nearby(glyphs, clusters)
            with SharedGlyphs(page, chars, metadata=metadata) as clusters:
                result = _reading_order._clean_nearby(glyphs, clusters)
        finally:
            page.close()
    assert_same_clean(reference, result, glyphs)
    # clean_glyphs sends the page here: two glyphs share a rounded origin cell.
    assert len({(round(g.x0), round(g.y0)) for g in glyphs}) < len(glyphs) and len(glyphs) > 300


@pytest.mark.parametrize('seed', range(6))
@pytest.mark.parametrize('budget', [None, 40, 400])
def test_clean_nearby_matches_the_replaced_code_on_hostile_stacks(monkeypatch, seed, budget):
    if budget is not None:
        monkeypatch.setattr(_reading_order, 'MAX_GLYPH_COMPARISONS', budget)
    rng = random.Random(seed)
    # Quarter-point grid: many round() ties, negative cells, exact and near duplicates,
    # neighbor-cell matches and over-full cells.
    glyphs = []
    for index in range(600):
        x0, y0 = rng.randrange(-12, 12) / 4, rng.randrange(-12, 12) / 4
        size = rng.choice((1, 1, 1.25, 2)) + rng.randrange(0, 2) / 8
        glyphs.append(Glyph(index, rng.choice('ab'), x0, y0, x0 + size, y0 + size))
    calls = []

    def clusters(first, second):
        calls.append((first.index, second.index))
        return (first.index * 7 + second.index) % 3

    for shared in (None, clusters):
        calls.clear()
        reference = reference_clean_nearby(glyphs, shared)
        reference_calls = list(calls)
        calls.clear()
        result = _reading_order._clean_nearby(glyphs, shared)
        assert_same_clean(reference, result, glyphs)
        assert calls == reference_calls  # same pairs, same order


def segment_points(handle, visible):
    matrix = tables._matrix(handle)
    a, b, c, d, e, f = multiply(matrix, visible)
    points = []
    for i in range(raw.FPDFPath_CountSegments(handle)):
        segment = raw.FPDFPath_GetPathSegment(handle, i)
        x, y = ctypes.c_float(), ctypes.c_float()
        assert segment and raw.FPDFPathSegment_GetPoint(segment, ctypes.byref(x), ctypes.byref(y))
        points.append((a * x.value + c * y.value + e, b * x.value + d * y.value + f))
    return points


def reference_edges_rejected(handle, visible, limit_x, limit_y):
    """The replaced filter_edges path test up to and including its size test."""
    matrix = tables._matrix(handle)
    if matrix is None:
        return True
    hs, vs = [], []
    tables._segments(handle, 5, multiply(matrix, visible), hs, vs)
    if len(hs) != 2 or len(vs) != 2:
        return True
    left, right = sorted(edge[0] for edge in vs)
    top, bottom = sorted(edge[0] for edge in hs)
    return right - left < limit_x or bottom - top < limit_y


@pytest.mark.parametrize(('source', 'index'), [('kdi-outlook', 7), ('boe-stability', 56), ('cern-poster', 0),
                                               ('irs-1040-2025', 0)])
def test_bounds_skip_only_paths_that_the_segment_readers_reject(source, index):
    settings = sailing_pdf.Settings(ocr='off')
    skipped = 0
    with sailing_pdf.open(real_pdf(source), settings=settings) as document:
        page = document._load(index)
        try:
            visible, (width, height) = visible_matrix(page), page_size(page)
            narrow = _native_visibility._Narrow(visible)
            fill, stroke = ctypes.c_int(), ctypes.c_int()
            for i in range(raw.FPDFPage_CountObjects(page.raw)):
                handle = raw.FPDFPage_GetObject(page.raw, i)
                if raw.FPDFPageObj_GetType(handle) != raw.FPDF_PAGEOBJ_PATH:
                    continue
                count = raw.FPDFPath_CountSegments(handle)
                if count in (4, 5) and narrow(handle, 2, 2):
                    skipped += 1
                    assert _native_visibility._rectangle(handle, visible) is None
                    xs, ys = zip(*segment_points(handle, visible))
                    assert max(xs) - min(xs) < 2 or max(ys) - min(ys) < 2
                if (count == 5 and raw.FPDFPath_GetDrawMode(handle, fill, stroke) and fill.value
                        and not stroke.value and narrow(handle, width * .3, height * .3, unstroked=True)):
                    skipped += 1
                    assert reference_edges_rejected(handle, visible, width * .3, height * .3)
        finally:
            page.close()
    assert skipped > 20


class FakePath:
    """Raw functions answering for one fake handle, to reach the guards directly."""

    def __init__(self, monkeypatch, bounds, matrix=(1, 0, 0, 1, 0, 0), stroke=False, ok=True):
        def get_bounds(_handle, *values):
            for value, number in zip(values, bounds):
                value.value = number
            return ok

        def get_mode(_handle, fill, stroked):
            fill.value, stroked.value = 1, stroke
            return True

        def get_matrix(_handle, target):
            target.a, target.b, target.c, target.d, target.e, target.f = matrix
            return True

        monkeypatch.setattr(raw, 'FPDFPageObj_GetBounds', get_bounds)
        monkeypatch.setattr(raw, 'FPDFPath_GetDrawMode', get_mode)
        monkeypatch.setattr(raw, 'FPDFPageObj_GetMatrix', get_matrix)


@pytest.mark.parametrize(('case', 'expected'), [
    ('thin', True), ('wide', False), ('failed_bounds', False), ('stroked', False), ('rotated', False),
    ('quarter_turn', True), ('nan', False), ('infinite', False), ('far_translation', False), ('near_limit', False)])
def test_bounds_guard_falls_back_to_reading_segments(monkeypatch, case, expected):
    bounds, options = (100, 100, 101.5, 300), {}
    if case == 'wide':
        bounds = (100, 100, 103, 300)
    elif case == 'failed_bounds':
        options = dict(ok=False)
    elif case == 'stroked':
        options = dict(stroke=True)
    elif case == 'rotated':
        options = dict(matrix=(.8, .6, -.6, .8, 0, 0))
    elif case == 'quarter_turn':
        options = dict(matrix=(0, 1, -1, 0, 50, 0))
    elif case == 'nan':
        bounds = (math.nan, 100, 101.5, 300)
    elif case == 'infinite':
        bounds = (100, 100, 101.5, math.inf)
    elif case == 'far_translation':
        options = dict(matrix=(1, 0, 0, 1, 1e9, 0))  # float32 error dominates the margin
    elif case == 'near_limit':
        bounds = (100, 100, 101.995, 300)  # within 0.01 pt of the 2 pt limit
    FakePath(monkeypatch, bounds, **options)
    narrow = _native_visibility._Narrow((1., 0., 0., -1., 0., 792.))
    assert narrow(object(), 2, 2) is expected


def reference_candidates(page, glyphs, texts, covers):
    """The replaced candidate loop of _covered_glyphs, verbatim apart from its result."""
    textpage = page.get_textpage()
    try:
        candidates = []
        matrix = visible_matrix(page)
        for glyph in glyphs:
            obj = raw.FPDFText_GetTextObject(textpage.raw, glyph.index)
            rank = texts.get(_native_visibility._key(obj))
            if rank is None:
                continue
            left, right, bottom, top = (ctypes.c_double() for _ in range(4))
            if not raw.FPDFText_GetCharBox(textpage.raw, glyph.index, ctypes.byref(left), ctypes.byref(right),
                                           ctypes.byref(bottom), ctypes.byref(top)):
                continue
            box = Box(*apply_rect(matrix, (left.value, bottom.value, right.value, top.value)))
            if not all(math.isfinite(v) for v in (box.x0, box.y0, box.x1, box.y1)) or box.width <= 0 or box.height <= 0:
                continue
            owner = next((color for cover, color, order in covers if order > rank
                          and cover.x0 + .1 <= box.x0 and box.x1 <= cover.x1 - .1
                          and cover.y0 + .1 <= box.y0 and box.y1 <= cover.y1 - .1), None)
            if owner is not None:
                candidates.append((glyph.index, box, owner))
                if len(candidates) > 64:
                    break
        return candidates
    finally:
        textpage.close()


@pytest.mark.parametrize(('source', 'index'), [('tempo-paired-pdf', 18), ('nasa-geos', 7), ('kdi-outlook', 7)])
def test_covered_glyph_candidates_match_the_replaced_loop(monkeypatch, source, index):
    settings = sailing_pdf.Settings(ocr='off')
    crops = []
    crop = _native_visibility._Renders.crop

    def recorded(self, box, scale, padding=0):
        if scale == 2:
            crops.append(box)
        return crop(self, box, scale, padding)

    monkeypatch.setattr(_native_visibility._Renders, 'crop', recorded)
    with sailing_pdf.open(real_pdf(source), settings=settings) as document:
        page = document._load(index)
        try:
            prepared = _characters(page, settings)
            known = _native_visibility._covers(page, min(8_000_000, settings.max_image_pixels))
            assert known is not None and known[1]
            texts, covers = known
            reference = reference_candidates(page, prepared[0], texts, covers)
            memo = {}
            _native_visibility._covered_glyphs(page, prepared, settings, memo)
        finally:
            page.close()
    if len(reference) > 64:
        assert not crops and memo['native_visibility_warnings'] == ('native_visibility_limit_exceeded',)
    else:
        assert crops == [box for _index, box, _owner in reference]
    if source != 'kdi-outlook':  # KDI: covers, but no glyph under one
        assert reference and 'native_occluded_indices' in memo
