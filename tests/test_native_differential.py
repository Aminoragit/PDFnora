# SPDX-License-Identifier: Apache-2.0
"""Seeded differential fuzzing: the native core against the pure-Python reference.

Each geometry and text function the native core exports is called twice on the same
generated input: natively, and with ``paper_columnfix._native`` cleared and ``_PyGlyph``
glyphs, as SAILING_PDF_PURE_PYTHON=1 runs. Results must be identical, floats bit for
bit (compared by ``float.hex``, so 0.0 and -0.0 differ). ``characters`` and
``path_rules`` read PDFium pages; tests/test_native.py compares them on whole PDFs.

Inputs are adversarial but valid: what PDFium and the passes after it can produce
(finite coordinates; char indices, unique where the line memo keys on them), pushed to
the edges: empty and single glyphs, identical, zero-size and inverted boxes, exact
ties, negative, tiny and huge coordinates, baselines a hair apart, turned glyphs, mixed
scripts and control characters, many rows and columns, and Settings anywhere inside
their validation, unbounded ints included. Non-finite coordinates never reach the
layout; test_non_finite_coordinates records how far the two paths still agree on them.

SAILING_PDF_FUZZ_ITERATIONS multiplies the cases per test (default 1) and
SAILING_PDF_FUZZ_SEED changes the seed; a failure names the case that reproduces it.
"""
from __future__ import annotations

import copy
import json
import math
import os
import pickle
import random
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

import pytest

from sailing_pdf import paper_columnfix as pc
from sailing_pdf.paper_columnfix import Box, Paragraph, Settings, TextLine, _PyGlyph

NATIVE = pc._native
pytestmark = pytest.mark.skipif(NATIVE is None, reason="native core not built")

SCALE = max(1, int(os.environ.get("SAILING_PDF_FUZZ_ITERATIONS") or 1))
SEED = os.environ.get("SAILING_PDF_FUZZ_SEED", "sailing-native")
SSIZE_MAX = sys.maxsize

if NATIVE is not None:
    class SubGlyph(NATIVE.Glyph):
        """A Glyph subclass: native lines then keep words as glyph tuples, not WordRuns."""

    GLYPHS = (NATIVE.Glyph, _PyGlyph)

TRAILING = ",.!?;:%)]}"  # punctuation that never starts a word
POOLS = (
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ",
    "0123456789",
    TRAILING,
    "([{-\u2010'\"/*&#@_~",
    "\u4e2d\u6587\u5b57\u9ad4\u6392\u7248\u6e2c\u8a66\u6771\u4eac",  # CJK
    "\ud55c\uae00\ubb38\uc7a5\uc774\uc904\ub9c8\ub2e4",  # Hangul
    "\u0300\u0301\u0308\u0323\u20d7",  # combining marks
    "\u0627\u0644\u0639\u0631\u0628\u064a\u05e9\u05dc\u05d5\u05dd",  # Arabic, Hebrew
    " \t\xa0\u3000\u2009\u200b\n",  # spaces: NBSP, ideographic, thin, zero width
    "\x00\x01\x1b\x1f\x7f\x85\ufeff\ufffd\u200e\ue000",  # controls, BOM, private use
    "\u0663\u0969\uff13\U0001d7d9",  # decimal digits beyond ASCII
    "\xe9\xdf\u03b1\u03a9\u0436\u0416\u01c5\u1f88",  # lower, upper and title case
    "\U0001f600\U00020000\U0001d49c",  # astral planes
)
MULTI = ("fi", "ffi", "e\u0301", "ab", "--", "")  # expanded or emptied glyph text
FILLERS = (" ", " ", "\t", "\xa0", "\u3000", "", "", "x", "  ", "\n", "-", "\u200b")
SPECIAL = (0.0, -0.0, 1e-9, -1e-9, 5e-324, 1.0, 2.0, 0.5, 4.5, 1.8, 0.1, 12.0, 15.0, 20.0)


def cases(name: str, count: int):
    """``count`` times the iteration scale seeded generators for one test."""
    for number in range(count * SCALE):
        label = f"{SEED}:{name}:{number}"
        yield label, random.Random(label)


@contextmanager
def pure():
    """The pure-Python reference path, as SAILING_PDF_PURE_PYTHON=1 selects it."""
    pc._native = None
    try:
        yield
    finally:
        pc._native = NATIVE


def canon(value):
    """A comparable form of a result; floats by their exact bits."""
    kind = type(value)
    if kind is float:
        return ("f", value.hex())
    if kind is bool or kind is int:
        return (kind.__name__, value)
    if value is None or kind is str:
        return value
    if isinstance(value, GLYPHS):
        return ("glyph", value.index, value.char, canon(value.x0), canon(value.y0),
                canon(value.x1), canon(value.y1), canon(value.cy), value.upright)
    if kind is Box:
        return ("box", canon(value.x0), canon(value.y0), canon(value.x1), canon(value.y1))
    if kind is TextLine:
        return ("line", value.text, canon(value.bbox),
                canon(tuple(tuple(word) for word in value._groups)), canon(value._word_texts))
    if kind is Paragraph:
        return ("paragraph", value.text, canon(value.bbox), canon(value.lines))
    if kind is list:
        return ["list", *map(canon, value)]
    if kind is tuple:
        return ("tuple", *map(canon, value))
    raise TypeError(f"no canonical form for {kind}")


def difference(native, python, path="result") -> str:
    """Where two canonical forms first differ, for failure messages."""
    if type(native) is type(python) and isinstance(native, (list, tuple)):
        if len(native) != len(python):
            return f"{path}: length {len(native)} != {len(python)}"
        for position, (a, b) in enumerate(zip(native, python)):
            if a != b:
                return difference(a, b, f"{path}[{position}]")
    return f"{path}: native {native!r} != reference {python!r}"


def assert_same(label: str, what: str, native, python) -> None:
    native, python = canon(native), canon(python)
    assert native == python, f"{label} {what}: {difference(native, python)}"


# ---------------------------------------------------------------- generators

def pick_char(rng: random.Random, pools) -> str:
    if rng.random() < 0.03:
        return rng.choice(MULTI)
    return rng.choice(rng.choice(pools))


def text_layout(rng: random.Random, columns: int | None = None):
    """Rows of words in one or more columns; content runs column by column."""
    pools = rng.sample(POOLS, rng.randint(1, 4))
    columns = columns or rng.choice((1, 1, 1, 2, 2, 3, 5))
    rows = rng.choice((1, 2, 3, 6, 12, 25, 40))
    size = rng.choice((1.0, 4.0, 8.0, 10.0, 10.0, 12.0, 24.0, 60.0))
    advance = size * rng.choice((0.5, 0.6, 1.0, rng.uniform(0.2, 1.2)))
    leading = size * rng.choice((1.0, 1.2, 1.25, 2.0, rng.uniform(0.3, 3.0)))
    column_width = rng.choice((60.0, 150.0, 200.0, 260.0, rng.uniform(20.0, 500.0)))
    gutter = rng.choice((0.0, 4.0, 8.0, 12.0, 15.0, 16.0, 30.0, rng.uniform(0.0, 80.0)))
    jitter = rng.choice((0.0, 0.0, 1e-12, 1e-6, 0.01, 0.1, 0.5, 1.0, 2.0))
    ragged = rng.random() < 0.5
    specs, raw = [], []
    for column in range(columns):
        left = 40.0 + column * (column_width + gutter)
        for row in range(rows):
            if rng.random() < 0.05:
                continue  # an empty line
            y = 50.0 + row * leading + rng.choice((0.0, 0.0, jitter, -jitter))
            x = left + (rng.uniform(0.0, 30.0) if ragged and rng.random() < 0.2 else 0.0)
            end = left + column_width * (rng.uniform(0.3, 1.0) if ragged else 1.0)
            while x < end and len(specs) < 2500:
                for _ in range(rng.randint(1, 12)):
                    char = pick_char(rng, pools)
                    width = advance * rng.choice((1.0, 1.0, 0.5, 1.5, 0.0))
                    shift = rng.choice((0.0,) * 12 + (jitter, -jitter, -0.4 * size, 0.3 * size))
                    height = size * rng.choice((1.0, 1.0, 1.0, 0.6, 0.0, 1.3))
                    specs.append([len(raw), char, x, y + shift, x + width, y + shift + height,
                                  rng.random() > 0.03])
                    raw.append(char)
                    x += width + rng.choice((0.0, 0.0, advance * 0.05, -advance * 0.1))
                spacing = rng.random()
                if spacing < 0.6:
                    raw.append(rng.choice(FILLERS))  # one char index between the words
                elif spacing < 0.7:
                    raw.extend(rng.choice(FILLERS) for _ in range(rng.randint(2, 8)))
                x += advance * rng.choice((0.0, 0.3, 0.5, 1.0, 2.0, 6.0, 30.0))
    return specs, raw


def two_columns(rng: random.Random):
    return text_layout(rng, 2)


def grid_layout(rng: random.Random):
    """Table-like cells: many rows and columns, short texts, shared edges."""
    pools = rng.sample(POOLS, rng.randint(1, 3))
    rows, columns = rng.randint(1, 60), rng.randint(1, 14)
    pitch_x, pitch_y = rng.choice((20.0, 35.0, 60.0)), rng.choice((6.0, 10.0, 14.0, 22.0))
    size = rng.choice((4.0, 6.0, 9.0))
    specs, raw = [], []
    for row in range(rows):
        for column in range(columns):
            x = 30.0 + column * pitch_x
            for _ in range(rng.randint(0, 5)):
                char = pick_char(rng, pools)
                specs.append([len(raw), char, x, 40.0 + row * pitch_y, x + size * 0.6,
                              40.0 + row * pitch_y + size, True])
                raw.append(char)
                x += size * 0.6
            raw.append(rng.choice(FILLERS))
    return specs, raw


def scatter_layout(rng: random.Random):
    """Boxes on a coarse lattice: exact ties, repeated boxes, zero and inverted sizes."""
    pools = rng.sample(POOLS, rng.randint(1, 5))
    lattice = rng.choice((0.5, 1.0, 3.0, 10.0))
    specs, raw = [], []
    for _ in range(rng.choice((0, 1, 2, 3, 5, 10, 30, 100))):
        if specs and rng.random() < 0.2:
            spec = list(rng.choice(specs))  # the same box again, under another index
            spec[0], spec[1] = len(raw), pick_char(rng, pools)
        else:
            x0, y0 = rng.randint(-5, 40) * lattice, rng.randint(-5, 40) * lattice
            width = rng.choice((0, 0, 1, 1, 2, 3, 8)) * lattice
            height = rng.choice((0, 1, 2, 2, 3, 8)) * lattice
            spec = [len(raw), pick_char(rng, pools), x0, y0, x0 + width, y0 + height,
                    rng.random() > 0.2]
            if rng.random() < 0.03:
                spec[2], spec[4] = spec[4], spec[2]  # an inverted box
            if rng.random() < 0.05:
                spec[2:6] = [rng.choice(SPECIAL) for _ in range(4)]
        specs.append(spec)
        raw.append(spec[1])
        if rng.random() < 0.3:
            raw.extend(rng.choice(FILLERS) for _ in range(rng.randint(1, 7)))
    return specs, raw


def vertical_layout(rng: random.Random):
    """Turned runs (stamps, axis titles) stacked vertically among upright glyphs."""
    specs, raw = [], []
    for _ in range(rng.randint(1, 4)):
        x, y = rng.uniform(0, 500), rng.uniform(0, 700)
        size = rng.choice((6.0, 10.0, 14.0))
        step = rng.choice((size, -size, size * 1.2))
        for _ in range(rng.randint(1, 25)):
            char = rng.choice(POOLS[0] + POOLS[1] + POOLS[4])
            specs.append([len(raw), char, x, y, x + size, y + size * 0.6, rng.random() < 0.2])
            raw.append(char)
            y += step
            if rng.random() < 0.1:
                raw.extend(" " * rng.randint(1, 9))
    return specs, raw


WORDS = ("the", "layout", "columns", "reading", "order", "glyph", "native", "python", "paper",
         "results", "identical", "between", "figure", "table", "values", "exam-", "ple",
         "data,", "(see", "Fig.", "1).", "e.g.", "50%", "\u4e2d\u6587", "\ud55c\uae00\ubb38\uc7a5",
         "na\u00efve", "\xe9t\xe9", "1.2", "Introduction")


def paper_layout(rng: random.Random):
    """A page of prose: sections of one to four columns, titles, captions, ragged ends."""
    width = rng.choice((612.0, 595.0))
    margin = rng.choice((36.0, 54.0, 72.0))
    size = rng.choice((8.0, 9.0, 10.0, 11.0))
    leading = size * rng.choice((1.15, 1.2, 1.3))
    specs, raw = [], []

    def put(word, x, y, scale):
        for char in word:
            specs.append([len(raw), char, x, y, x + scale * 0.5, y + scale, True])
            raw.append(char)
            x += scale * 0.5
        raw.append(" ")
        return x + scale * 0.3

    top = 60.0
    if rng.random() < 0.5:  # a title over everything
        scale, x = size * rng.choice((1.5, 2.0)), margin + rng.uniform(0, 80)
        for word in rng.choices(WORDS, k=rng.randint(2, 7)):
            x = put(word, x, top, scale)
        top += 3 * scale
    for _ in range(rng.choice((1, 1, 2))):
        columns = rng.choice((1, 2, 2, 2, 3, 3, 4))
        gutter = rng.choice((10.0, 12.0, 14.0, 18.0, 24.0, 30.0, 36.0))
        column_width = (width - 2 * margin - (columns - 1) * gutter) / columns
        rows = rng.randint(4, 24)
        level = rng.random() < 0.5  # baselines level across the columns
        for column in range(columns):
            left, y = margin + column * (column_width + gutter), top
            if rng.random() < 0.2:
                x = put(f"{rng.randint(1, 9)}.", left, y, size)
                put(rng.choice(("Introduction", "Methods", "results")), x, y, size)
                y += leading * 1.5
            for _ in range(rows):
                if not level and rng.random() < 0.1:
                    y += leading * 0.8  # a paragraph break
                scale = size if rng.random() > 0.05 else size * 0.7  # caption or footnote
                right = left + column_width * (rng.uniform(0.3, 1.0) if rng.random() < 0.15 else 1.0)
                x = left + (size if rng.random() < 0.1 else 0.0)
                baseline = y + rng.choice((0.0,) * 8 + (0.01, -0.01, 0.3))
                while True:
                    word = rng.choice(WORDS)
                    if x + len(word) * scale * 0.5 > right:
                        break
                    x = put(word, x, baseline + rng.choice((0.0,) * 20 + (-0.3 * scale,)), scale)
                y += leading
        top += (rows + 4) * leading
    return specs, raw


LAYOUTS = (text_layout, text_layout, two_columns, grid_layout, scatter_layout, vertical_layout,
           paper_layout, paper_layout)


def generate(rng: random.Random, layout=None):
    """Glyph specs ``(index, char, x0, y0, x1, y1, upright)`` and the char array."""
    layout = layout or rng.choice(LAYOUTS)
    specs, raw = layout(rng)
    if layout is not paper_layout:
        del specs[rng.choice((300, 300, 300, 800, 2500)):]  # mostly small, some full pages
    if rng.random() < 0.5:  # half the cases elsewhere than a page: tiny, huge, negative
        scale = rng.choice((1.0, 1.0, 0.5, 2.0, 1e-9, 1e-3, 1e3, 1e6))
        offsets = (0.0, 0.0, -300.0, -1e6, 1e6, 1e9, -1e9, 1e12, -1e12, 0.1, 1e-9)
        dx, dy = rng.choice(offsets), rng.choice(offsets)
        for spec in specs:
            spec[2], spec[4] = spec[2] * scale + dx, spec[4] * scale + dx
            spec[3], spec[5] = spec[3] * scale + dy, spec[5] * scale + dy
    if rng.random() < 0.2:
        rng.shuffle(specs)  # content order need not follow the page
    if rng.random() < 0.1:
        raw = raw[:rng.randint(0, len(raw))]  # indices beyond the char array
    elif rng.random() < 0.1:
        raw = raw + [rng.choice(FILLERS) for _ in range(rng.randint(1, 10))]
    return [tuple(spec) for spec in specs], raw


def shared_indices(rng: random.Random, specs):
    """Some glyphs take another's index; only the line memo needs indices unique."""
    if len(specs) < 2 or rng.random() < 0.7:
        return specs
    indices = [spec[0] for spec in specs]
    return [(rng.choice(indices) if rng.random() < 0.2 else spec[0], *spec[1:]) for spec in specs]


def glyph_pair(specs, rng: random.Random | None = None):
    """The same glyphs as native Glyph (a few as a subclass) and as the reference _PyGlyph."""
    subclass = rng is not None and rng.random() < 0.1
    native = [(SubGlyph if subclass and rng.random() < 0.3 else NATIVE.Glyph)(*spec)
              for spec in specs]
    return native, [_PyGlyph(*spec) for spec in specs]


def twins(native, python):
    """Map lists of reference glyphs to lists of the matching native glyphs."""
    position = {id(glyph): k for k, glyph in enumerate(python)}
    return lambda run: [native[position[id(glyph)]] for glyph in run]


def random_settings(rng: random.Random) -> Settings:
    """Defaults, or any values Settings accepts."""
    if rng.random() < 0.4:
        return Settings()

    def ratio():
        return rng.choice((1e-9, 0.01, 0.14, 0.35, 0.48, 0.75, 1.0, 1, rng.uniform(1e-9, 1.0)))

    def positive():
        return rng.choice((1e-9, 0.5, 1, 4.7, 10.0, 12, 80.0, 1e6, 1e300,
                           rng.uniform(0.0, 50.0) + 1e-9))

    def count():
        return rng.choice((1, 1, 2, 3, 6, 14, 40, 10**6, 2**31, 2**62 + 1, 2**63, 10**30))

    return Settings(minimum_column_lines=count(), minimum_line_characters=count(),
                    minimum_line_width_ratio=ratio(), pair_distance=positive(),
                    pair_fraction=ratio(), line_gap_factor=positive(),
                    paragraph_gap_factor=positive(), minimum_confidence=ratio())


HEADING_PARTS = (
    ("", ".", ".1", ".1.2", "..", ". ", ".x"),
    (" ", "  ", "\t", "\u3000", "\xa0", ""),
    ("Intro", "a", "Z", "\xc9", "1", ""),
)


def line_text(rng: random.Random) -> str:
    """Texts that probe numbered headings, hyphenation, stripping and lengths."""
    shape = rng.randrange(5)
    if shape == 0:
        return "".join(pick_char(rng, POOLS) for _ in range(rng.randint(0, 40)))
    if shape == 1:
        return str(rng.randint(0, 99)) + "".join(rng.choice(part) for part in HEADING_PARTS)
    if shape == 2:
        return rng.choice(("exam-", "co-", "-", "x", "", " ", "  padded  ", "\u3000wide\u3000"))
    if shape == 3:
        return rng.choice(("\u0663. Arabic digit", "\uff11 Fullwidth", "\U0001d7d9 Math", "\xe9t\xe9"))
    return " ".join(rng.choice(("word", "long", "prose", "x", "\u4e2d\u6587"))
                    for _ in range(rng.randint(1, 12)))


def synthetic_lines(rng: random.Random):
    """Line specs as later passes build TextLines: tuple, list or no word groups, any boxes."""
    page = rng.choice((612.0, 595.0, 300.0, 2000.0))
    paired = rng.random() < 0.6
    specs, y = [], 40.0
    for _ in range(rng.choice((0, 1, 2, 5, 12, 30, 70))):
        height = rng.choice((0.0, 1.0, 6.0, 9.0, 10.0, 10.0, 14.0, 24.0, rng.uniform(0.0, 40.0)))
        if paired and rng.random() < 0.85:
            gap = rng.choice((5.0, 12.0, 20.0, 40.0))
            right = rng.random() < 0.5
            x0 = page / 2 + gap / 2 if right else rng.choice((40.0, 41.0, 60.0))
            x1 = page - 40.0 if right else page / 2 - gap / 2
        else:
            x0, x1 = rng.uniform(0, page / 2), rng.uniform(page / 2, page)
        if rng.random() < 0.05:
            x0, x1 = x1, x0  # an inverted box
        y += rng.choice((0.0, 0.0, height * 0.5, height * 1.2, height * 3.0, rng.uniform(-5, 30)))
        groups = []
        for _ in range(rng.choice((0, 1, 1, 2, 5))):
            groups.append([(rng.randint(0, 10**6), pick_char(rng, POOLS), x0, y, x0 + 5.0,
                            y + height * rng.choice((1.0, 1.0, 0.5, 0.0, 2.0)), True)
                           for _ in range(rng.randint(1, 6))])
        specs.append((line_text(rng), (x0, y, x1, y + height), groups, rng.random() < 0.2))
    return page, specs


def build_lines(specs, glyph_type):
    lines = []
    for text, box, groups, as_lists in specs:
        groups = [[glyph_type(*glyph) for glyph in group] for group in groups]
        groups = tuple(groups) if as_lists else tuple(tuple(group) for group in groups)
        lines.append(TextLine(text, Box(*box), groups))
    return lines


# --------------------------------------------------------------------- tests

def test_glyph_type_matches_the_python_glyph():
    for label, rng in cases("glyph", 300):
        values = [rng.choice(SPECIAL + (rng.uniform(-1e12, 1e12), rng.uniform(-1, 1)))
                  for _ in range(4)]
        spec = (rng.choice((0, 1, 2**31, SSIZE_MAX, -1, -SSIZE_MAX - 1)), pick_char(rng, POOLS),
                *values, rng.random() < 0.5)
        glyph, python = NATIVE.Glyph(*spec), _PyGlyph(*spec)
        assert_same(label, "glyph", glyph, python)
        assert_same(label, "bbox", glyph.bbox, python.bbox)
        for clone in (pickle.loads(pickle.dumps(glyph)), copy.copy(glyph), copy.deepcopy(glyph)):
            assert type(clone) is NATIVE.Glyph
            assert_same(label, "copy", clone, python)
        glyph.upright = python.upright = not spec[6]
        assert_same(label, "turned", glyph, python)


def test_reads_left_to_right_split_upright_and_text_rows():
    for label, rng in cases("rows", 150):
        specs, _ = generate(rng)
        specs = shared_indices(rng, specs)
        for order in ("generated", "index", "reversed"):
            ordered = (specs if order == "generated" else sorted(specs) if order == "index"
                       else specs[::-1])
            native, python = glyph_pair(ordered, rng)
            result = pc._reads_left_to_right(native)
            with pure():
                expected = pc._reads_left_to_right(python)
            assert_same(label, f"reads_left_to_right ({order})", result, expected)
        extra = rng.randint(0, 3)  # the same glyph objects listed twice
        result = pc._split_upright(native + native[:extra]), pc._text_rows(native + native[:extra])
        with pure():
            expected = (pc._split_upright(python + python[:extra]),
                        pc._text_rows(python + python[:extra]))
        assert_same(label, "split_upright, text_rows", result, expected)


def test_word_groups_and_text_block():
    for label, rng in cases("words", 120):
        specs, raw = generate(rng)
        specs = shared_indices(rng, specs)
        native, python = glyph_pair(specs, rng)
        twin = twins(native, python)
        with pure():
            rows = pc._text_rows(python)
        runs = rows + [python, sorted(python, key=lambda g: g.index), python[::-1]]
        for position, run in enumerate(runs):
            if len(run) > 2 and rng.random() < 0.5:
                start = rng.randrange(len(run))
                run = run[start:start + rng.randint(1, len(run))]
            result = pc._word_groups(twin(run), raw)
            with pure():
                expected = pc._word_groups(run, raw)
            assert_same(label, f"word groups of run {position}", result, expected)
        result = pc.text_block(native, raw)
        with pure():
            expected = pc.text_block(python, raw)
        assert_same(label, "text_block", result, expected)


def check_word_runs(label: str, line: TextLine) -> None:
    """A native line's words behave as the tuple of glyph tuples they stand for."""
    runs = line._groups
    groups = tuple(tuple(word) for word in runs)
    assert len(runs) == len(groups) and list(runs) == list(groups), label
    for position in range(-len(groups), len(groups)):
        assert runs[position] == groups[position], label
    for position in (len(groups), -len(groups) - 1):
        with pytest.raises(IndexError):
            runs[position]
    assert repr(runs) == repr(groups), label
    clone = pickle.loads(pickle.dumps(runs))
    assert type(clone) is tuple and canon(clone) == canon(groups), label


def line_passes(rng: random.Random, page_width: float):
    """Arguments of consecutive _get_lines passes over one memo, as _upright_layout makes."""
    passes = [{}, {"maximum_gap": 15}]
    for _ in range(rng.randint(0, 4)):
        choice = rng.random()
        if choice < 0.3:
            passes.append({"column_split": rng.choice((page_width / 2, rng.uniform(-50, page_width)))})
        elif choice < 0.6:
            gutters = sorted(rng.uniform(0, page_width) for _ in range(rng.randint(1, 3)))
            passes.append({"column_splits": gutters, "gutter_gap": rng.choice((8.0, 15.0, 0.0))})
        elif choice < 0.8:
            passes.append({"maximum_gap": rng.choice((8, 12, 15, 0.0, -3.0, 1e9, rng.uniform(0, 40)))})
        else:
            passes.append({})
    return passes


def test_lines_across_passes_sharing_a_memo():
    for label, rng in cases("lines", 45):
        specs, raw = generate(rng)
        settings = random_settings(rng)
        page_width = rng.choice((612.0, 595.0, 1e-9, 1e6, rng.uniform(1.0, 2000.0)))
        native, python = glyph_pair(specs, rng)
        with pure():
            rows = pc._text_rows(python)
        twin = twins(native, python)
        native_rows = [twin(row) for row in rows]
        native_memo, python_memo = {}, {}
        for number, arguments in enumerate(line_passes(rng, page_width)):
            result = pc._get_lines(native, raw, settings, rows=native_rows, memo=native_memo,
                                   **arguments)
            with pure():
                expected = pc._get_lines(python, raw, settings, rows=rows, memo=python_memo,
                                         **arguments)
            assert_same(label, f"pass {number} {arguments}", result, expected)
            for line in result:
                if type(line._groups) is not tuple:
                    check_word_runs(label, line)
        # The native memo lets _upright_layout skip the 15 pt pass; that must not matter.
        native_memo, python_memo = {}, {}
        lines = pc._get_lines(native, raw, settings, rows=native_rows, memo=native_memo)
        narrow = (lines if native_memo.get("largest_kept_gap", math.inf) <= 15 else
                  pc._get_lines(native, raw, settings, maximum_gap=15, rows=native_rows,
                                memo=native_memo))
        with pure():
            pc._get_lines(python, raw, settings, rows=rows, memo=python_memo)
            expected = pc._get_lines(python, raw, settings, maximum_gap=15, rows=rows,
                                     memo=python_memo)
        assert_same(label, "15 pt lines", narrow, expected)
        result = pc._get_lines(tuple(native), raw, settings)  # each side forms its own rows
        with pure():
            expected = pc._get_lines(tuple(python), raw, settings)
        assert_same(label, "own rows", result, expected)


def test_column_split_wide_rows_type_size_and_paragraphs():
    for label, rng in cases("blocks", 200):
        if rng.random() < 0.5:
            specs, raw = generate(rng, rng.choice((text_layout, two_columns, grid_layout,
                                                   paper_layout)))
            settings = random_settings(rng) if rng.random() < 0.3 else Settings()
            native_glyphs, python_glyphs = glyph_pair(specs, rng)
            native = pc._get_lines(native_glyphs, raw, settings)
            with pure():
                python = pc._get_lines(python_glyphs, raw, settings)
            page = rng.choice((612.0, 595.0, max([s[4] for s in specs], default=1.0) + 40))
        else:
            page, specs = synthetic_lines(rng)
            settings = random_settings(rng)
            native, python = build_lines(specs, NATIVE.Glyph), build_lines(specs, _PyGlyph)
        if native and rng.random() < 0.1:
            native, python = native + native[:3], python + python[:3]  # the same lines twice
        if rng.random() < 0.3:
            native, python = tuple(native), tuple(python)
        for alignment in (False, True):
            result = pc._column_split(native, page, settings, require_alignment=alignment)
            with pure():
                expected = pc._column_split(python, page, settings, require_alignment=alignment)
            assert_same(label, f"column_split (alignment {alignment})", result, expected)
        result = pc._wide_rows(native, settings.minimum_line_characters)
        with pure():
            expected = pc._wide_rows(python, settings.minimum_line_characters)
        assert_same(label, "wide_rows", result, expected)
        result = [pc._type_size(line) for line in native]
        with pure():
            expected = [pc._type_size(line) for line in python]
        assert_same(label, "type_size", result, expected)
        result = pc.paragraph_blocks(native, settings)
        with pure():
            expected = pc.paragraph_blocks(python, settings)
        assert_same(label, "paragraph_blocks", result, expected)


def test_upright_layout_and_side_paragraphs():
    for label, rng in cases("layout", 50):
        specs, raw = generate(rng, rng.choice((paper_layout, paper_layout, None)))
        settings = random_settings(rng) if rng.random() < 0.3 else Settings()
        page = rng.choice((612.0, 595.0, max([s[4] for s in specs], default=1.0) + 40))
        native, python = glyph_pair(specs, rng)
        upright, turned = pc._split_upright(native)
        result = (pc._upright_layout(upright, raw, settings, page),
                  pc._side_paragraphs(turned, raw))
        with pure():
            upright, turned = pc._split_upright(python)
            expected = (pc._upright_layout(upright, raw, settings, page),
                        pc._side_paragraphs(turned, raw))
        assert_same(label, "upright layout, side paragraphs", result, expected)


def test_zero_size_glyphs_keep_the_sign_of_zero():
    """Medians of zero sizes: sorted() keeps 0.0 and -0.0 in input order, as must the core."""
    zeros = ((0.0, 0.0), (0.0, -0.0), (-0.0, 0.0), (-0.0, -0.0))  # (start, end): end - start
    for label, rng in cases("zeros", 150):
        specs = []
        for index in range(rng.choice((1, 2, 5, 17, 18, 19, 40, 101, 1000))):
            x0, x1 = rng.choice(zeros) if rng.random() < 0.7 else (0.0, rng.choice((1.0, 3.0, -1.0)))
            y0, y1 = rng.choice(zeros) if rng.random() < 0.7 else (0.0, rng.choice((0.5, 2.0, -2.0)))
            specs.append((index, rng.choice("ab ."), x0, y0, x1, y1, True))
        native, python = glyph_pair(specs)
        groups = [specs[k:k + rng.randint(1, 50)] for k in range(0, len(specs), 50)]
        line = (" ".join("x" * len(g) for g in groups), (0.0, 0.0, 1.0, 1.0), groups, False)
        native_line, = build_lines([line], NATIVE.Glyph)
        python_line, = build_lines([line], _PyGlyph)
        raw = [spec[1] for spec in specs]
        result = (pc._type_size(native_line), pc._text_rows(native), pc._word_groups(native, raw),
                  pc._get_lines(native, raw, Settings()))
        with pure():
            expected = (pc._type_size(python_line), pc._text_rows(python),
                        pc._word_groups(python, raw), pc._get_lines(python, raw, Settings()))
        assert_same(label, "zero sizes", result, expected)


def test_settings_counts_beyond_ssize_t():
    """Settings accepts ints of any size; the core once raised OverflowError for them."""
    lines = [TextLine(f"{side} column line {k} with enough text",
                      Box(x0, 50.0 + 12 * k, x0 + 240.0, 60.0 + 12 * k))
             for side, x0 in (("left", 40.0), ("right", 320.0)) for k in range(20)]
    for value in (1, 2**62 + 1, SSIZE_MAX, SSIZE_MAX + 1, 2**64 + 1, 10**30):
        for settings in (Settings(minimum_column_lines=value),
                         Settings(minimum_line_characters=value),
                         Settings(minimum_column_lines=value, minimum_line_characters=value)):
            result = (pc._column_split(lines, 612.0, settings),
                      pc._wide_rows(lines, settings.minimum_line_characters))
            with pure():
                expected = (pc._column_split(lines, 612.0, settings),
                            pc._wide_rows(lines, settings.minimum_line_characters))
            assert_same(f"count {value}", "column_split, wide_rows", result, expected)
    assert pc._column_split(lines, 612.0, Settings())[0] is not None  # the pages do split


def run_isolated(code: str, *, pure_python: bool = False) -> str:
    """Run ``code`` in a fresh interpreter on this package, so a crash fails one test only."""
    env = dict(os.environ)
    env.pop("SAILING_PDF_PURE_PYTHON", None)
    if pure_python:
        env["SAILING_PDF_PURE_PYTHON"] = "1"
    paths = [str(Path(pc.__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
    process = subprocess.run([sys.executable, "-c", code, *paths], capture_output=True,
                             text=True, env=env, timeout=300, check=False)
    assert process.returncode == 0, (f"exit status {process.returncode:#x} (a crash: rebuild the "
                                     f"native core from _native.c)\n{process.stderr[-3000:]}")
    return process.stdout


INDEX_CALLS = (
    ("reads_left_to_right", lambda glyphs, raw: pc._reads_left_to_right(glyphs)),
    ("split_upright", lambda glyphs, raw: pc._split_upright(glyphs)),
    ("text_rows", lambda glyphs, raw: pc._text_rows(glyphs)),
    ("word_groups", lambda glyphs, raw: pc._word_groups(glyphs, raw)),
    ("text_block", lambda glyphs, raw: pc.text_block(glyphs, raw)),
    ("lines", lambda glyphs, raw: pc._get_lines(glyphs, raw, Settings())),
    ("side_paragraphs", lambda glyphs, raw: pc._side_paragraphs(glyphs, raw)),
)


def extreme_index_mismatches(count: int) -> list[str]:
    """Native/reference differences for glyph indices at the ends of Py_ssize_t.

    Char-array indices from PDFium are small and non-negative, but nothing in the
    native core may read outside the char array or overflow for other indices.
    """
    pools = (range(-12, 0), range(12), (2**53 - 1, 2**53, 2**53 + 1, 2**53 + 2),
             (SSIZE_MAX - 2, SSIZE_MAX - 1, SSIZE_MAX), (-SSIZE_MAX - 1, -SSIZE_MAX, -2**62))
    population = sorted({index for pool in pools for index in pool})
    found = []
    for label, rng in cases("indices", count):
        indices = rng.sample(population, rng.choice((2, 5, 20, len(population))))
        if rng.random() < 0.5:
            indices.sort()
        raw = [rng.choice(FILLERS) for _ in range(rng.randint(0, 16))]
        specs = []
        for position, index in enumerate(indices):
            x = rng.choice((position * rng.choice((3.0, 4.5, 8.0)), 0.0, 6.0))  # ties by index
            y = rng.choice((0.0, 0.0, 0.0, 12.0))
            specs.append((index, rng.choice("ab.,"), x, y, x + rng.choice((2.0, 3.0)), y + 9.0,
                          rng.random() < 0.9))
        native, python = glyph_pair(specs)
        for name, call in INDEX_CALLS:
            result = canon(call(native, raw))
            with pure():
                expected = canon(call(python, raw))
            if result != expected:
                found.append(f"{label} {name}: {difference(result, expected)}")
    return found


def test_extreme_indices_match_and_stay_in_bounds():
    """Negative indices once made the core read raw[-k] out of bounds (a crash)."""
    output = run_isolated(
        "import json, sys; sys.path[:0] = sys.argv[1:3]; import test_native_differential as t; "
        "print(json.dumps(t.extreme_index_mismatches(60)))")
    assert json.loads(output) == []


def test_unconfigured_core_raises_instead_of_crashing():
    """With SAILING_PDF_PURE_PYTHON=1 nothing configures the core; lines() used a NULL class."""
    output = run_isolated(
        "import sys; sys.path[:0] = sys.argv[1:3]\n"
        "from sailing_pdf import _native, paper_columnfix as pc\n"
        "assert pc._native is None\n"
        "glyph = _native.Glyph(0, 'a', 0.0, 0.0, 1.0, 1.0)\n"
        "calls = (lambda: _native.lines([[glyph]], ['a'], 4.7, None, (), 15.0, {}, pc.Box,"
        " pc.TextLine), lambda: _native.paragraph_blocks([], 0.8), lambda: glyph.bbox)\n"
        "for call in calls:\n"
        "    try:\n"
        "        call()\n"
        "    except RuntimeError as error:\n"
        "        print(error)\n", pure_python=True)
    assert output.splitlines() == ["_native.configure() was not called"] * 3


NON_FINITE = (math.nan, math.inf, -math.inf)
# Each call gets (glyphs, lines, raw, page width).
NON_FINITE_CALLS = {
    "split_upright": lambda glyphs, lines, raw, page: pc._split_upright(glyphs),
    "word_groups": lambda glyphs, lines, raw, page: pc._word_groups(glyphs, raw),
    "column_split": lambda glyphs, lines, raw, page: pc._column_split(lines, page, Settings()),
    "wide_rows": lambda glyphs, lines, raw, page: pc._wide_rows(lines, 14),
    "reads_left_to_right": lambda glyphs, lines, raw, page: pc._reads_left_to_right(glyphs),
    "text_rows": lambda glyphs, lines, raw, page: pc._text_rows(glyphs),
    "lines": lambda glyphs, lines, raw, page: pc._get_lines(glyphs, raw, Settings()),
    "type_size": lambda glyphs, lines, raw, page: [pc._type_size(line) for line in lines],
    "paragraph_blocks": lambda glyphs, lines, raw, page: pc.paragraph_blocks(lines, Settings()),
    "upright_layout": lambda glyphs, lines, raw, page: pc._upright_layout(glyphs, raw, Settings(), page),
}


def outcome(call, *args):
    """A call's canonical result, or the error the Python passes raise for NaN or inf."""
    try:
        return canon(call(*args))
    except (ValueError, OverflowError) as error:  # int() or round() of NaN or inf
        return ("raised", type(error).__name__)


def test_non_finite_coordinates():
    """NaN and infinite coordinates are outside the core's contract; nothing may crash.

    No such glyph reaches the layout. _characters (both cores) drops a char box unless
    left + bottom + right + top is finite and maps it with the finite visible matrix
    (page_box accepts finite boxes only); float32 values cannot overflow that double
    arithmetic, and 0 < x1 - x0 <= max_width bounds the result. The passes that make
    glyphs later (_native_hyphens, _native_mapping) check math.isfinite themselves, and
    the rest (_visible_glyphs, _native_geometry, _native_grid_words) clip, negate or
    scale finite glyphs by finite factors (coordinates stay below about 1e85). With NaN,
    Python's max()/min() and sorts depend on argument order, and the core's do not
    imitate that: reads_left_to_right, text_rows, lines, type_size, paragraph_blocks and
    the layouts built on them may differ. The functions in ``agreeing`` still match.
    """
    agreeing = ("split_upright", "word_groups", "column_split", "wide_rows")
    for label, rng in cases("non-finite", 40):
        specs, raw = generate(rng, rng.choice((text_layout, scatter_layout, grid_layout)))
        share = rng.choice((0.01, 0.1, 0.5, 1.0))
        specs = [tuple(rng.choice(NON_FINITE) if 2 <= k <= 5 and rng.random() < share else value
                       for k, value in enumerate(spec)) for spec in specs]
        native, python = glyph_pair(specs)
        page, line_specs = synthetic_lines(rng)
        line_specs = [(text, tuple(rng.choice(NON_FINITE) if rng.random() < share else v for v in box),
                       groups, as_lists) for text, box, groups, as_lists in line_specs]
        native_lines = build_lines(line_specs, NATIVE.Glyph)
        python_lines = build_lines(line_specs, _PyGlyph)
        for name, call in NON_FINITE_CALLS.items():
            result = outcome(call, native, native_lines, raw, page)
            with pure():
                expected = outcome(call, python, python_lines, raw, page)
            if name in agreeing:
                assert result == expected, f"{label} {name}: {difference(result, expected)}"
