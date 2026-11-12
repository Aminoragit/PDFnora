# SPDX-License-Identifier: Apache-2.0
"""Runtime selection diagnostics using a pinned real scan and actual frozen TSV."""

import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest
import sailing_pdf
from sailing_pdf import _ocr, _ocr_runtime
from test_real_mapping_early_release import original_word as original_word
from cache_files import cached

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def scan():
    path = cached("web-real-corpus/nist-handbook.pdf")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == (
        "2274bff0b4707f762948f5277eeb2bc2c008f60d66421dd38209bdd1e72fbf41"
    )
    evidence = json.loads((ROOT / "docs/linux-ocr-install-results.json").read_text(encoding="utf-8"))
    tsv = evidence["cases"][0]["calls"][0]["tsv"].encode()
    return path, tsv


def test_each_page_reports_auto_external_after_native_load_failure(scan, monkeypatch):
    path, tsv = scan
    monkeypatch.setattr(_ocr_runtime, "_native_unavailable", False)
    monkeypatch.setattr(_ocr_runtime.importlib.util, "find_spec", lambda _name: object())
    monkeypatch.setattr(_ocr_runtime, "external_command", lambda *_args: ["existing-tesseract"])
    calls = []

    def recognize(command, payload, **kwargs):
        calls.append((command, kwargs["timeout"]))
        assert payload.startswith(b"\x89PNG")
        return (77, b"") if len(calls) == 1 else (0, tsv)

    monkeypatch.setattr(_ocr, "run_bounded", recognize)
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(
        ocr="force", ocr_languages="eng", ocr_refine=False,
    )) as document:
        first = document[40].extract()
        second = document[40].extract()  # New Page has its own diagnostic/memo.
    assert first.text == second.text and "journals" in first.text
    assert "ocr_runtime_fallback" in first.diagnostics.warnings
    assert "ocr_runtime_fallback" in second.diagnostics.warnings
    assert len(calls) == 3 and calls[0][0][0] == sys.executable
    assert all(c[0][0] == "existing-tesseract" for c in calls[1:])
    assert 0 < calls[1][1] <= calls[0][1]


def test_explicit_external_success_is_not_native_fallback(scan, monkeypatch):
    path, tsv = scan
    monkeypatch.setattr(_ocr_runtime, "_native_unavailable", False)
    requests = []
    monkeypatch.setattr(_ocr_runtime, "external_command", lambda name: requests.append(name) or ["selected-external"])
    calls = []

    def recognize(command, _payload, **_kwargs):
        calls.append(command)
        return 0, tsv

    monkeypatch.setattr(_ocr, "run_bounded", recognize)
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(
        ocr="force", ocr_languages="eng", ocr_refine=False, tesseract_command="chosen-path",
    )) as document:
        result = document[40].extract()
    assert "journals" in result.text and "ocr_runtime_fallback" not in result.diagnostics.warnings
    assert requests == ["chosen-path"] and len(calls) == 1
    assert calls[0][0] == "selected-external" and not _ocr_runtime._native_unavailable


def test_missing_runtimes_fail_before_image_preparation(scan, monkeypatch):
    path, _tsv = scan
    monkeypatch.setattr(_ocr_runtime, "_native_unavailable", False)
    monkeypatch.setattr(_ocr_runtime.importlib.util, "find_spec", lambda _name: None)
    monkeypatch.setattr(_ocr_runtime, "external_command", lambda *_args: None)

    def forbidden(*_args, **_kwargs):
        raise AssertionError("unavailable OCR prepared or recognized an image")

    monkeypatch.setattr(_ocr, "_scan_scale", forbidden)
    monkeypatch.setattr(_ocr, "run_bounded", forbidden)
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="force")) as document:
        with pytest.raises(RuntimeError, match="^ocr_unavailable$"):
            document[40].extract()


def test_explicit_external_error_never_retries_a_different_engine(scan, monkeypatch):
    path, _tsv = scan
    monkeypatch.setattr(_ocr_runtime, "_native_unavailable", False)
    requests = []
    monkeypatch.setattr(_ocr_runtime, "external_command", lambda name: requests.append(name) or ["selected-external"])
    calls = []

    def recognize(command, _payload, **_kwargs):
        calls.append(command)
        return 77, b""

    monkeypatch.setattr(_ocr, "run_bounded", recognize)
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(
        ocr="force", ocr_refine=False, tesseract_command="chosen-path",
    )) as document:
        with pytest.raises(RuntimeError, match="^ocr_failed$"):
            document[40].extract()
    assert requests == ["chosen-path"] and len(calls) == 1
    assert not _ocr_runtime._native_unavailable


def test_auto_fallback_timeout_retains_attempt_provenance(scan, monkeypatch):
    path, _tsv = scan
    monkeypatch.setattr(_ocr_runtime, "_native_unavailable", False)
    monkeypatch.setattr(_ocr_runtime.importlib.util, "find_spec", lambda _name: object())
    monkeypatch.setattr(_ocr_runtime, "external_command", lambda *_args: ["existing-tesseract"])
    # This real page has a native text layer, so force admission solely to
    # inspect optional OCR failure propagation; this is not an auto-gate test.
    monkeypatch.setattr(_ocr, "_candidate", lambda *_args: True)
    calls = []

    def recognize(command, _payload, **_kwargs):
        calls.append(command)
        if len(calls) == 1:
            return 77, b""
        raise TimeoutError

    monkeypatch.setattr(_ocr, "run_bounded", recognize)
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="auto", ocr_refine=False)) as document:
        result = document[40].extract()
    assert len(calls) == 2
    assert "ocr_timeout" in result.diagnostics.warnings
    assert "ocr_runtime_fallback" in result.diagnostics.warnings


def test_native_word_runtime_unavailable_is_not_an_ordinary_model_failure(original_word, monkeypatch):
    from sailing_pdf import _native_mapping as mapping, _process

    page, prepared, group, _checks, settings = original_word
    monkeypatch.setattr(_ocr_runtime, "_native_unavailable", False)
    monkeypatch.setattr(_ocr_runtime.importlib.util, "find_spec", lambda _name: object())
    monkeypatch.setattr(_ocr_runtime, "external_command", lambda *_args: None)
    monkeypatch.setattr(mapping, "_candidates", lambda *_args: [group])
    monkeypatch.setattr(mapping, "_initial_candidates", lambda *_args: [])
    calls = []

    def recognize(command, _payload, **_kwargs):
        calls.append(command)
        return 77, b""

    monkeypatch.setattr(_process, "run_bounded", recognize)
    memo = {}
    assert mapping.repair(page, prepared, settings, memo) is prepared
    assert memo["native_mapping_warnings"] == ("native_mapping_unavailable",)
    assert len(calls) == 1 and _ocr_runtime._native_unavailable
    assert not memo.get("ocr_runtime_fallback")


@pytest.mark.parametrize("outcome", ["success", "error"])
def test_native_word_repair_external_provenance_survives_worker_json(original_word, monkeypatch, outcome):
    from sailing_pdf import _native_mapping as mapping, _process, _ocr_regions, _isolated
    from sailing_pdf.extraction import extract_page, DocumentResult

    page, prepared, group, checks, settings = original_word
    monkeypatch.setattr(_ocr_runtime, "_native_unavailable", True)
    requests, calls = [], []
    monkeypatch.setattr(_ocr_runtime, "external_command", lambda *_args: requests.append(True) or ["selected-external"])
    monkeypatch.setattr(mapping, "_candidates", lambda *_args: [group])
    monkeypatch.setattr(mapping, "_initial_candidates", lambda *_args: [])

    def recognize(command, _payload, **_kwargs):
        calls.append(command)
        return (0 if outcome == "success" else 77), b""

    monkeypatch.setattr(_process, "run_bounded", recognize)
    monkeypatch.setattr(_ocr_regions, "_frame_words", lambda *_args: {
        i: [SimpleNamespace(**word) for word in check["words"]]
        for i, check in enumerate(checks)
    })
    memo = {}
    revised = mapping.repair(page, prepared, settings, memo)
    assert len(requests) == len(calls) == 1  # External exit 77 never retries itself.
    assert memo["ocr_runtime_fallback"] is True
    assert memo["native_mapping_warnings"] == (
        "native_mapping_refined" if outcome == "success" else "native_mapping_failed",
    )
    assert revised is prepared if outcome == "error" else revised is not prepared
    memo["prepared"] = revised
    with sailing_pdf.open(
        cached("web-real-corpus/tempo-paired.pdf"), settings=sailing_pdf.Settings(ocr="off"),
    ) as document:
        result = extract_page(document, 22, memo=memo)
    assert result.diagnostics.warnings.count("ocr_runtime_fallback") == 1
    value = json.loads(DocumentResult(96, (result,), "test-current-engine").to_json())
    value["pages"][0]["number"] = 1
    assert json.loads(_isolated._decode_result(value, settings).to_json()) == value
