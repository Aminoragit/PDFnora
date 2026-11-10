# SPDX-License-Identifier: Apache-2.0
"""Exact anchor decisions on captured public inputs and original word boxes."""

from dataclasses import replace
import hashlib
import json
import math
from pathlib import Path
import sys
import types

import pytest

from sailing_pdf import _human_order as human

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def snapshots():
    captured = json.loads((ROOT / "docs/web-real-anchor-input.json").read_text())
    source = captured["before_runtime_source"]
    assert captured["before_runtime_sha256"] in {
        hashlib.sha256(source.encode()).hexdigest(),
        hashlib.sha256(source.replace("\n", "\r\n").encode()).hexdigest(),
    }
    module = types.ModuleType("sailing_pdf._anchor_baseline")
    module.__package__ = "sailing_pdf"
    sys.modules[module.__name__] = module
    exec(compile(source, "<authenticated-anchor-baseline>", "exec"), module.__dict__)
    component = json.loads((ROOT / "docs/web-real-anchor-word-component.json").read_text())
    assert (
        component["input_sha256"]
        == "fa218769e59512c0f2ffc73f2280ddfa2a2d23821837833082510b51b991daac"
    )
    yield captured, component, module
    del sys.modules[module.__name__]


def elements(rows):
    return [
        human.Element(row["key"], human.Box(*row["box"]), row["text"], row["kind"]) for row in rows
    ]


class CountedBox:
    def __init__(self, box, counter):
        self.box, self.counter = box, counter

    def __getattr__(self, name):
        return getattr(self.box, name)

    @property
    def center_y(self):
        self.counter[0] += 1
        return self.box.center_y


def test_captured_irs_root_keeps_keys_paths_and_warnings(snapshots):
    captured, _, _ = snapshots
    assert len(captured["calls"]) == 1 and captured["calls"][0]["anchors"] == []
    call = captured["calls"][0]
    kwargs = {
        name: tuple(human.Box(*box) for box in value)
        if name in ("containers", "row_containers")
        else value
        for name, value in call["kwargs"].items()
    }
    result = human.order_elements(
        elements(call["entries"]), call["width"], call["height"], **kwargs
    )
    assert result.keys == tuple(call["keys"])
    assert result.paths == tuple(call["paths"])
    assert result.warnings == tuple(call["warnings"])


def test_real_word_component_keeps_decisions_with_less_vertical_work(
    snapshots, record_testsuite_property
):
    _, component, baseline = snapshots
    entries = elements(component["entries"])
    before_count, after_count = [0], [0]
    old = baseline._anchor_numbers(
        [replace(e, bbox=CountedBox(e.bbox, before_count)) for e in entries]
    )
    new = human._anchor_numbers([replace(e, bbox=CountedBox(e.bbox, after_count)) for e in entries])
    assert old == new == dict(component["anchors"])
    assert after_count[0] < before_count[0]
    record_testsuite_property("old_center_y_reads", before_count[0])
    record_testsuite_property("new_center_y_reads", after_count[0])
    result = human.order_elements(entries, 612, 792)
    assert result.keys == tuple(component["keys"])
    assert result.paths == tuple(component["paths"])
    assert result.warnings == tuple(component["warnings"])


@pytest.mark.parametrize("case", ["same_start_tie", "inclusive_float_window"])
def test_real_word_geometry_ties_and_float_boundaries_match_baseline(snapshots, case):
    _, component, baseline = snapshots
    entries = {e.key: e for e in elements(component["entries"])}
    number, target, other = entries[234], entries[235], entries[238]
    if case == "same_start_tie":
        pair = [number, replace(other, bbox=target.bbox), target]
        assert (
            human._anchor_numbers(pair) == baseline._anchor_numbers(pair) == {number.key: other.key}
        )
    else:
        bound = number.bbox.x1 + max(18, number.bbox.height * 2)
        for x in (math.nextafter(bound, -math.inf), math.nextafter(bound, math.inf)):
            box = human.Box(x, target.bbox.y0, x + target.bbox.width, target.bbox.y1)
            pair = [number, replace(target, bbox=box)]
            assert human._anchor_numbers(pair) == baseline._anchor_numbers(pair)


def test_original_word_metadata_above_optional_limit_stays_cheap():
    source = json.loads((ROOT / "docs/web-real-two-column-before.json").read_text())
    entries = [
        human.Element(i, human.Box(*w[:4]), w[4])
        for i, w in enumerate(w for w in source["words"] if w[1] < 500)
    ]
    count = [0]
    assert len(entries) == 558
    assert (
        human._anchor_numbers([replace(e, bbox=CountedBox(e.bbox, count)) for e in entries]) == {}
    )
    assert count == [0]


def test_duplicate_real_element_keys_still_fail_before_ordering(snapshots):
    _, component, _ = snapshots
    first, second = elements(component["entries"])[:2]
    with pytest.raises(ValueError, match="reading_order_duplicate_id"):
        human.order_elements([first, replace(second, key=first.key)], 612, 792)
