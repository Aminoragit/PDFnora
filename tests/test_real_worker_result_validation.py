# SPDX-License-Identifier: Apache-2.0
"""Worker JSON boundary on an actual, unchanged TEMPO table extraction."""

from copy import deepcopy
import hashlib
import json
from pathlib import Path

import pytest
import sailing_pdf
from sailing_pdf import _isolated
from cache_files import cached

ROOT = Path(__file__).resolve().parents[1]
REFERENCE_SHA256 = "418a2286c178614c74cddb1bde76c3e3c5c109c6424aa50a9f7b679c29f7bdab"


@pytest.fixture
def actual_result():
    path = ROOT / "docs/web-real-worker-result-reference.json"
    assert hashlib.sha256(path.read_bytes()).hexdigest() == REFERENCE_SHA256
    return deepcopy(json.loads(path.read_text(encoding="utf-8"))["result"])


def _table(result):
    return next(b for b in result["pages"][0]["blocks"] if b["type"] == "table")


def test_actual_table_result_roundtrips_without_changing_metadata(actual_result):
    restored = _isolated._decode_result(actual_result, sailing_pdf.Settings())
    assert json.loads(restored.to_json()) == actual_result


@pytest.mark.parametrize("fault", ["page_nan", "pixel_bool", "zero_span", "warning_string", "cell_text_type"])
def test_mutated_actual_worker_result_is_rejected(actual_result, fault):
    page = actual_result["pages"][0]
    if fault == "page_nan":
        page["width"] = float("nan")
    elif fault == "pixel_bool":
        page["blocks"][0]["bbox"]["x"] = True
    elif fault == "zero_span":
        _table(actual_result)["cells"][0]["row_span"] = 0
    elif fault == "warning_string":
        page["diagnostics"]["warnings"] = "ocr_applied"
    else:
        _table(actual_result)["cells"][0]["text"] = ["not text"]
    with pytest.raises(ValueError, match="^worker_result_invalid$"):
        _isolated._decode_result(actual_result, sailing_pdf.Settings())


def test_public_isolation_rejects_bad_geometry_before_publishing(
    monkeypatch, tmp_path, actual_result
):
    actual_result["pages"][0]["height"] = float("inf")
    payload = json.dumps({"status": "ok", "result": actual_result}).encode()
    monkeypatch.setattr(_isolated, "run_bounded", lambda *_a, **_k: (0, payload))
    output = tmp_path / "output"
    path = cached("web-real-corpus/tempo-paired.pdf")
    with pytest.raises(ValueError, match="^worker_result_invalid$"):
        sailing_pdf.extract_isolated(
            path, output,
            settings=sailing_pdf.Settings(ocr="off"), render_pages=False,
            extract_images=False,
        )
    assert not output.exists()


def test_actual_single_page_isolated_result_keeps_xfa_diagnostic():
    source = cached("web-real-corpus/ircc-imm5257e.pdf")
    assert hashlib.sha256(source.read_bytes()).hexdigest() == (
        "0dc03b24e7914a178ad29e2cfae811045835a1d36d7a3c35f040251d0aca562e"
    )
    result = sailing_pdf.extract_isolated(
        source, settings=sailing_pdf.Settings(ocr="off", isolation_timeout=10),
        render_pages=False, extract_images=False,
    )
    assert len(result.pages) == 1
    assert result.pages[0].diagnostics.kind == "unsupported_xfa"
    assert "xfa_dynamic_content_not_extracted" in result.pages[0].diagnostics.warnings
    assert hashlib.sha256(result.text.encode()).hexdigest() == (
        "a68b6b158382ab3127da4b0e9d7da04bc4e72d184f6494bb6a75f21884b19ec8"
    )


@pytest.mark.parametrize("fault", ["unknown_block", "page_limit", "text_limit"])
def test_actual_worker_result_types_and_limits_are_distinct(actual_result, fault):
    settings = sailing_pdf.Settings()
    expected = "worker_result_invalid"
    if fault == "unknown_block":
        actual_result["pages"][0]["blocks"][0]["type"] = "unknown"
    elif fault == "page_limit":
        actual_result["pages"].append(deepcopy(actual_result["pages"][0]))
        settings = sailing_pdf.Settings(max_pages=1)
        expected = "page_limit_exceeded"
    else:
        settings = sailing_pdf.Settings(max_output_chars=1)
        expected = "output_limit_exceeded"
    with pytest.raises(ValueError, match="^" + expected + "$"):
        _isolated._decode_result(actual_result, settings)


@pytest.mark.parametrize("fault", ["invalid_utf8", "duplicate_key", "surrogate_text"])
def test_public_worker_json_parser_rejects_ambiguous_payload(monkeypatch, actual_result, fault):
    payload = json.dumps({"status": "ok", "result": actual_result}).encode()
    if fault == "invalid_utf8":
        payload = payload.replace(b'"status"', b'"stat\xffus"', 1)
        error = RuntimeError
    elif fault == "duplicate_key":
        payload = payload.replace(b'"dpi": 96', b'"dpi": 72, "dpi": 96', 1)
        error = ValueError
    else:
        actual_result["pages"][0]["blocks"][0]["content"] = "\ud800"
        payload = json.dumps({"status": "ok", "result": actual_result}).encode()
        error = ValueError
    monkeypatch.setattr(_isolated, "run_bounded", lambda *_a, **_k: (0, payload))
    path = cached("web-real-corpus/tempo-paired.pdf")
    with pytest.raises(error, match="^worker_result_invalid$"):
        sailing_pdf.extract_isolated(path)


def test_public_worker_json_parser_preserves_actual_table_result(monkeypatch, actual_result):
    payload = json.dumps({"status": "ok", "result": actual_result}).encode()
    monkeypatch.setattr(_isolated, "run_bounded", lambda *_a, **_k: (0, payload))
    result = sailing_pdf.extract_isolated(cached("web-real-corpus/tempo-paired.pdf"))
    assert json.loads(result.to_json()) == actual_result


@pytest.mark.parametrize("fault", ["different_requested_dpi", "inconsistent_pixel_width"])
def test_public_result_geometry_must_match_requested_dpi(monkeypatch, actual_result, fault):
    if fault == "different_requested_dpi":
        requested = 72
    else:
        requested = 96
        actual_result["pages"][0]["width_px"] += 1
    payload = json.dumps({"status": "ok", "result": actual_result}).encode()
    monkeypatch.setattr(_isolated, "run_bounded", lambda *_a, **_k: (0, payload))
    path = cached("web-real-corpus/tempo-paired.pdf")
    with pytest.raises(ValueError, match="^worker_result_invalid$"):
        sailing_pdf.extract_isolated(
            path, dpi=requested,
        )
