# SPDX-License-Identifier: Apache-2.0
"""Table and math extraction share original page rules without sharing filters."""

import hashlib
import json
from pathlib import Path

import sailing_pdf
from sailing_pdf import _ocr, _process, extraction, tables
from sailing_pdf import _table_backgrounds
from cache_files import cached

ROOT = Path(__file__).resolve().parents[1]


def _check_original_rule_reuse(monkeypatch, *, filter_fraction_for_tables=False):
    reference = json.loads(
        (ROOT / "docs/web-real-two-column-structure-final.json").read_text()
    )
    path = cached("web-real-corpus/dino-iccv2021.pdf")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == reference["input_sha256"]
    native_rules, reads = tables.ruling_edges, []

    def counted(page, **kwargs):
        result = native_rules(page, **kwargs)
        reads.append(result)
        return result

    def forbidden(*_args, **_kwargs):
        raise AssertionError("rule reuse started OCR")

    monkeypatch.setattr(extraction, "ruling_edges", counted)
    monkeypatch.setattr(tables, "ruling_edges", counted)
    monkeypatch.setattr(_ocr, "run_bounded", forbidden)
    monkeypatch.setattr(_process, "run_bounded", forbidden)
    if filter_fraction_for_tables:
        native_filter = _table_backgrounds.filter_edges

        def filtered(*args, **kwargs):
            horizontal, vertical = native_filter(*args, **kwargs)
            kept = [edge for edge in horizontal if edge[0] != 681.625]
            assert len(kept) == len(horizontal) - 1
            return kept, vertical

        monkeypatch.setattr(_table_backgrounds, "filter_edges", filtered)
    with sailing_pdf.open(
        path, settings=sailing_pdf.Settings(ocr="auto", ocr_languages="eng")
    ) as document:
        page = document[2]
        result = page.extract()
        assert result.text == reference["text"]
        assert result.markdown == reference["markdown"]
        assert [list(word) for word in page.get_text("words")] == reference["words"]
        if filter_fraction_for_tables:
            assert set(result.diagnostics.warnings) == set(reference["warnings"]) | {
                "table_background_edges_ignored"
            }
        else:
            assert list(result.diagnostics.warnings) == reference["warnings"]
        assert len(reads) == 1
        assert (
            json.loads(json.dumps(page._memo["native_math_structure_work"]))
            == reference["math_structure_work"]
        )
        assert page._memo["native_math_structure_rules"] == tuple(reads[0][0])


def test_original_table_and_equation_rules_are_read_once(monkeypatch):
    _check_original_rule_reuse(monkeypatch)


def test_table_filter_does_not_remove_the_original_fraction_rule(monkeypatch):
    _check_original_rule_reuse(monkeypatch, filter_fraction_for_tables=True)
