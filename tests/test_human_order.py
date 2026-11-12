# SPDX-License-Identifier: Apache-2.0
"""THR paper scenarios, adapted to ID-only boxes without its harness dependencies."""
from __future__ import annotations

import random
from collections import Counter

import pytest

from sailing_pdf import Box
from sailing_pdf._human_order import Element, order_elements


def test_filled_raster_run_cannot_split_a_crossing_text_box():
    elements = [Element(0, Box(20, 20, 380, 40), 'Upper row'),
                Element(1, Box(20, 60, 380, 80), 'Lower row'),
                Element(2, Box(30, 120, 90, 140), 'Left note'),
                Element(3, Box(300, 120, 380, 140), 'Right note')]
    expected = order_elements(elements, 400, 300)
    actual = order_elements(elements, 400, 300, vertical=tuple(range(100, 251)))
    assert actual.keys == expected.keys
    assert actual.paths == expected.paths


def test_genuine_vertical_rule_still_orders_both_columns():
    elements = columns((30, 380), title=False)
    result = order_elements(elements[::-1], 720, 540, vertical=(350,))
    assert result.keys == tuple(e.key for e in elements)


def columns(starts, *, overlapping=False, title=True):
    elements = [Element(0, Box(20, 10, 690, 45), "Spanning title")] if title else []
    key = 1
    width = 330 if overlapping else 170 if len(starts) == 3 else 290
    for column, x in enumerate(starts):
        for row in range(3):
            y = 100 + row * 65 + column * (4 if overlapping else 0)
            elements.append(Element(key, Box(x, y, x + width, y + 44), f"Body {key}"))
            key += 1
    return elements


@pytest.mark.parametrize("starts,overlap", [((30, 380), False), ((20, 260, 500), False),
    ((30, 350), True), ((20, 245, 470), True)])
def test_thr_column_completion_survives_shuffled_or_overlapping_boxes(starts, overlap):
    elements = columns(starts, overlapping=overlap)
    expected = [e.key for e in elements]
    random.Random(42).shuffle(elements)
    result = order_elements(elements, 720, 540)
    assert list(result.keys) == expected
    assert len(result.paths) == len(expected)
    assert Counter(result.keys) == Counter(expected)


def test_spanning_midpage_header_finishes_upper_columns_first():
    upper = columns((30, 380))
    lower = [Element(e.key + 10, Box(e.bbox.x0, e.bbox.y0 + 280, e.bbox.x1, e.bbox.y1 + 280),
                     e.text) for e in columns((30, 380), title=False)]
    separator = Element(10, Box(20, 330, 690, 360), "New section")
    elements = [*upper, separator, *lower]
    result = order_elements(list(reversed(elements)), 720, 800)
    assert list(result.keys) == [e.key for e in elements]


def test_horizontal_rule_creates_major_zones_before_columns():
    elements = [Element(0, Box(20, 20, 280, 80), "Top left"),
                Element(1, Box(350, 20, 650, 80), "Top right"),
                Element(2, Box(20, 220, 280, 280), "Bottom left"),
                Element(3, Box(350, 220, 650, 280), "Bottom right")]
    result = order_elements(elements[::-1], 720, 540, horizontal=(150,))
    assert result.keys == (0, 1, 2, 3)
    assert result.paths[0].startswith("root.zone:0")
    assert result.paths[-1].startswith("root.zone:1")


def test_border_panels_keep_title_and_body_together():
    elements = [Element(0, Box(25, 25, 180, 45), "Left title"),
                Element(1, Box(25, 100, 180, 120), "Left body"),
                Element(2, Box(350, 25, 600, 45), "Right title"),
                Element(3, Box(350, 70, 600, 90), "Right body")]
    result = order_elements(elements[::-1], 720, 540,
        containers=(Box(10, 10, 300, 200), Box(330, 10, 700, 200)))
    assert result.keys == (0, 1, 2, 3)
    assert result.paths[0].startswith("root.panel:0")
    assert result.paths[2].startswith("root.panel:1")


def test_number_fragment_remains_with_its_title_and_all_payloads_survive():
    elements = [Element(0, Box(20, 20, 30, 36), "②"),
                Element(1, Box(40, 20, 230, 36), "Second item title"),
                Element(2, Box(20, 100, 30, 116), "①"),
                Element(3, Box(40, 100, 230, 116), "First item title")]
    result = order_elements(elements[::-1], 300, 400)
    assert result.keys == (0, 1, 2, 3)  # Visual position has priority over numeric semantics.
    assert result.paths[0] == result.paths[1]
    assert Counter(elements[key].text for key in result.keys) == Counter(e.text for e in elements)


def test_explicit_table_and_image_are_atomic():
    elements = columns((30, 380))
    elements[5] = Element(5, elements[5].bbox, "a | b\n1 | 2", "table")
    elements[6] = Element(6, elements[6].bbox, "figure", "image")
    result = order_elements(elements[::-1], 720, 540)
    assert result.keys == tuple(range(7))
    assert Counter(result.keys) == Counter(e.key for e in elements)


def test_duplicate_ids_are_rejected():
    with pytest.raises(ValueError, match="reading_order_duplicate_id"):
        order_elements([Element(1, Box(0, 0, 10, 10)), Element(1, Box(20, 0, 30, 10))], 100, 100)


def test_major_zone_divider_precedes_panel_column_order():
    entries, panels = [], []
    for panel, (x, y) in enumerate(((20, 50), (380, 50), (20, 420), (380, 420))):
        panels.append(Box(x, y, x + 300, y + 300))
        for row in range(3):
            key = panel * 3 + row
            entries.append(Element(key, Box(x + 20, y + 30 + row * 70, x + 260, y + 60 + row * 70),
                                   f"Item {key}"))
    result = order_elements(entries[::-1], 720, 800, horizontal=(380,), containers=panels)
    assert result.keys == tuple(range(12))


def test_many_form_rules_do_not_exhaust_column_analysis_depth():
    entries = [Element(i, Box(20, 20 + i * 30, 650, 32 + i * 30), f"Section {i}")
               for i in range(12)]
    for i in range(4):
        entries.append(Element(12 + i, Box(20, 400 + i * 20, 390, 410 + i * 20), f"Instructions {i}"))
        entries.append(Element(16 + i, Box(420, 400 + i * 20, 600, 410 + i * 20), f"Field label {i}"))
    result = order_elements(entries[::-1], 700, 550, horizontal=tuple(40 + i * 30 for i in range(12)))
    assert result.keys == tuple(range(20))


def test_wide_instructions_do_not_become_headers_over_adjacent_input_labels():
    # Width 380 exceeds .68 * region width 550; the former width 370 skipped
    # header eligibility entirely. Four equal right-column starts must count
    # separately when rejecting these otherwise eligible instructions.
    entries = [Element(i, Box(20, 40 + i * 20, 400, 50 + i * 20), f"Body {i}") for i in range(4)]
    entries += [Element(4 + i, Box(420, 40 + i * 20, 570, 50 + i * 20), f"Label {i}") for i in range(4)]
    result = order_elements(entries[::-1], 612, 220)
    assert result.keys == tuple(range(8))
