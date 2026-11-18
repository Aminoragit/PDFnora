# SPDX-License-Identifier: Apache-2.0
"""CLI contract: isolation and time-limit options, exit statuses and error codes."""
from __future__ import annotations

import ast
import builtins
import hashlib
import json
import re
from pathlib import Path

import pytest

from sailing_pdf import DocumentResult
from sailing_pdf import __main__ as cli
from cache_files import cached

PACKAGE = Path(cli.__file__).resolve().parent
# What the isolated and worker processes forward to the parent as an error code.
CODE = re.compile(r"[a-z][a-z0-9_]{0,79}")

# Codes the library raises that cannot reach the CLI, and why. A new code must go
# either into sailing_pdf.__main__.ERROR_CODES or here.
NOT_FROM_CLI = {
    # Argument checks of APIs the CLI never calls, or whose internal callers satisfy them.
    "document_closed": "Document used after close(); extract() owns its Document for the whole call",
    "invalid_text_format": "Page.get_text() option check; the CLI never calls get_text()",
    "page_index_must_be_integer": "Document.load_page() argument check; extraction uses internal indices",
    "page_index_out_of_range": "Document.load_page() argument check; extraction uses internal indices",
    "pass_exactly_one_of_source_or_stream": "sailing_pdf.open() argument check; the CLI calls extract()",
    "unsupported_filetype": "sailing_pdf.open(filetype=...) check; the CLI calls extract()",
    "pdf_stream_must_be_binary": "stream input check; the CLI passes a file path",
    "pixmap_closed": "Pixmap methods; the CLI never creates a Pixmap",
    "reading_order_duplicate_id": "order_elements() argument check; every caller numbers elements with enumerate()",
    # Editing API (Document/Page edit methods, _edit.py); the CLI only extracts.
    "invalid_rect": "editing API; the CLI never edits documents",
    "bitmap_allocation_failed": "editing API; the CLI never edits documents",
    "invalid_opacity": "editing API; the CLI never edits documents",
    "annotation_create_failed": "editing API; the CLI never edits documents",
    "invalid_width": "editing API; the CLI never edits documents",
    "invalid_point": "editing API; the CLI never edits documents",
    "invalid_text": "editing API; the CLI never edits documents",
    "annotation_index_must_be_integer": "editing API; the CLI never edits documents",
    "annotation_index_out_of_range": "editing API; the CLI never edits documents",
    "invalid_fontsize": "editing API; the CLI never edits documents",
    "page_content_update_failed": "editing API; the CLI never edits documents",
    "annotation_rect_failed": "editing API; the CLI never edits documents",
    "font_load_failed": "editing API; the CLI never edits documents",
    "annotation_color_failed": "editing API; the CLI never edits documents",
    "annotation_border_failed": "editing API; the CLI never edits documents",
    "annotation_points_failed": "editing API; the CLI never edits documents",
    "fontfile_required_for_text": "editing API; the CLI never edits documents",
    "text_object_failed": "editing API; the CLI never edits documents",
    "annotation_content_failed": "editing API; the CLI never edits documents",
    "page_reference_stale": "editing API; the CLI never edits documents",
    "invalid_rotation": "editing API; the CLI never edits documents",
    "pass_exactly_one_of_filename_or_stream": "editing API; the CLI never edits documents",
    "cannot_delete_every_page": "editing API; the CLI never edits documents",
    "cannot_overwrite_open_source": "editing API; the CLI never edits documents",
    "page_move_failed": "editing API; the CLI never edits documents",
    "pdf_import_failed": "editing API; the CLI never edits documents",
    # Existing-text editing (Page.search_for/replace_text/delete_text, Document.replace_text).
    "invalid_text_operator": "text editing API; the CLI never edits documents",
    "text_code_mapping_failed": "text editing API; the CLI never edits documents",
    "text_editing_needs_sailing_engine": "text editing API; the CLI never edits documents",
    "text_geometry_failed": "text editing API; the CLI never edits documents",
    "text_source_read_failed": "text editing API; the CLI never edits documents",
    "text_source_span_unsupported": "text editing API; the CLI never edits documents",
    "text_in_form_xobject_unsupported": "text editing API; the CLI never edits documents",
    "invalid_new": "text editing API; the CLI never edits documents",
    "invalid_count": "text editing API; the CLI never edits documents",
    "invalid_fit": "text editing API; the CLI never edits documents",
    "invalid_align": "text editing API; the CLI never edits documents",
    "type3_font_replacement_unsupported": "text editing API; the CLI never edits documents",
    "text_edit_verification_failed": "text editing API; the CLI never edits documents",
    "actual_text_unsupported": "text editing API; the CLI never edits documents",
    "vertical_text_unsupported": "text editing API; the CLI never edits documents",
    "text_graphics_state_unsupported": "text editing API; the CLI never edits documents",
    "replacement_too_wide": "text editing API; the CLI never edits documents",
    "overlapping_text_matches": "text editing API; the CLI never edits documents",
    "overlapping_text_source_spans": "text editing API; the CLI never edits documents",
    "match_spans_lines": "text editing API; the CLI never edits documents",
    "too_many_matches": "text editing API; the CLI never edits documents",
    # Caught inside the library and turned into a page warning or another error code.
    "image_external_transform_not_applied": "_image_blocks() records it as a page warning",
    "image_skipped_pixel_limit": "_image_blocks() records it as a page warning",
    "page_render_failed": "extract_page() keeps the page text and warns page_not_rendered",
    "process_timeout": "run_bounded() callers convert it to isolation_timeout, ocr_timeout or a warning",
    "native_visibility_deactivation_failed": "_covered_glyphs() keeps the glyphs, warns native_visibility_failed",
    "native_visibility_inactive_state_unconfirmed": "_covered_glyphs() keeps the glyphs, warns native_visibility_failed",
    "native_visibility_restored_pixels_changed": "_covered_glyphs() keeps the glyphs, warns native_visibility_failed",
    "native_overprint_deactivation_failed": "filter_glyphs() keeps the glyphs, warns native_visibility_failed",
    "native_overprint_inactive_state_unconfirmed": "filter_glyphs() keeps the glyphs, warns native_visibility_failed",
    "native_overprint_restored_pixels_changed": "filter_glyphs() keeps the glyphs, warns native_visibility_failed",
    # Raised in the Tesseract adapter process, which exits 1; the parent reports ocr_failed.
    "ocr_frame_limit": "_tesseract.py runs as a separate process; its failure becomes ocr_failed",
    "ocr_pixel_limit": "_tesseract.py runs as a separate process; its failure becomes ocr_failed",
    "ocr_variable_invalid": "_tesseract.py runs as a separate process; its failure becomes ocr_failed",
    "ocr_variable_reset_failed": "_tesseract.py runs as a separate process; its failure becomes ocr_failed",
}

# Control-flow exceptions whose messages are diagnostic reasons, never error codes.
INTERNAL_EXCEPTIONS = {
    "Uncertain": "_native_math_structure.repair() catches it and warns native_math_structure_uncertain",
}

REAL_PDF = "ircc-imm5257e.pdf"
REAL_SHA256 = "0dc03b24e7914a178ad29e2cfae811045835a1d36d7a3c35f040251d0aca562e"


def _literals(node):
    """The strings an argument can be: ``"code"`` or ``"a" if test else "b"``."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        yield node.value
    elif isinstance(node, ast.IfExp):
        yield from _literals(node.body)
        yield from _literals(node.orelse)


def _callee(node):
    return node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute) else None


def _exception_name(name):
    builtin = getattr(builtins, name, None)
    return (isinstance(builtin, type) and issubclass(builtin, BaseException)) or name.endswith(("Error", "Exception"))


def _raised_codes():
    """``code -> ["module.py:line", ...]`` for exceptions built with one literal code.

    Covers ``raise ValueError("code")``, exceptions built now and raised later
    (``failure = RuntimeError("code")``), conditional literals, any class raised
    directly with a literal, and module helpers that raise their own parameter
    (``def failed(code): raise RuntimeError(code)`` called as ``failed("ocr_timeout")``).
    Also returns the INTERNAL_EXCEPTIONS names that were seen.
    """
    found, internal = {}, set()
    for path in sorted(PACKAGE.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
        helpers = {}
        for function in ast.walk(tree):
            if isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
                parameters = [a.arg for a in (*function.args.posonlyargs, *function.args.args)]
                for node in ast.walk(function):
                    if (isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call)
                            and len(node.exc.args) == 1 and isinstance(node.exc.args[0], ast.Name)
                            and node.exc.args[0].id in parameters):
                        helpers[function.name] = parameters.index(node.exc.args[0].id)
        raised_calls = {id(node.exc) for node in ast.walk(tree)
                        if isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call)}
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or (name := _callee(node.func)) is None:
                continue
            if name in INTERNAL_EXCEPTIONS:
                internal.add(name)
                continue
            if (_exception_name(name) or id(node) in raised_calls) and len(node.args) == 1 and not node.keywords:
                argument = node.args[0]
            elif name in helpers and len(node.args) > helpers[name]:
                argument = node.args[helpers[name]]
            else:
                continue
            for value in _literals(argument):
                if CODE.fullmatch(value):
                    found.setdefault(value, []).append(f"{path.name}:{node.lineno}")
    return found, internal


@pytest.fixture(scope="module")
def raised():
    return _raised_codes()


def test_every_library_error_code_is_known_to_the_cli(raised):
    found, _internal = raised
    # The scan itself works: a plain raise, a conditional literal and a raising helper.
    assert {"invalid_settings", "pdf_password_required", "ocr_no_text"} <= set(found)
    unknown = {code: sites for code, sites in found.items()
               if code not in cli.ERROR_CODES and code not in NOT_FROM_CLI}
    assert not unknown, ("add these codes to sailing_pdf.__main__.ERROR_CODES, or to "
                         f"NOT_FROM_CLI with the reason they cannot reach the CLI: {unknown}")


def test_error_code_lists_are_consistent(raised):
    found, internal = raised
    assert all(CODE.fullmatch(code) for code in cli.ERROR_CODES)
    assert not set(NOT_FROM_CLI) & cli.ERROR_CODES
    assert set(NOT_FROM_CLI) <= set(found), "remove codes the library no longer raises"
    assert set(INTERNAL_EXCEPTIONS) <= internal, "remove exceptions the library no longer raises"


@pytest.fixture
def extract_calls(monkeypatch):
    """Replace extract() and record its keyword arguments."""
    calls = []

    def fake_extract(_source, _output_dir=None, **options):
        calls.append(options)
        return DocumentResult(96, (), "test-engine")

    monkeypatch.setattr(cli, "extract", fake_extract)
    return calls


@pytest.mark.parametrize("options, isolated, timeout, memory_mb", [
    ([], False, 60, 512),
    (["--isolated"], True, 60, 512),
    (["--timeout", "30"], True, 30, 512),
    (["--memory-mb", "256"], True, 60, 256),
    (["--timeout", "2.5", "--memory-mb", "1024", "--isolated"], True, 2.5, 1024),
])
def test_timeout_and_memory_limit_imply_isolation(extract_calls, capsysbinary, options, isolated,
                                                  timeout, memory_mb):
    assert cli.main(["input.pdf", *options]) == 0
    (call,) = extract_calls
    assert call["isolated"] is isolated
    assert call["settings"].isolation_timeout == timeout
    assert call["settings"].isolation_memory_mb == memory_mb
    assert call["settings"].worker_timeout is None
    assert capsysbinary.readouterr().err == b""


@pytest.mark.parametrize("extra, isolated", [([], False), (["--timeout", "30"], True)])
def test_worker_timeout_bounds_workers_without_implying_isolation(extract_calls, capsysbinary,
                                                                  extra, isolated):
    assert cli.main(["input.pdf", "--worker-timeout", "5", "--workers", "2", *extra]) == 0
    (call,) = extract_calls
    assert call["workers"] == 2
    assert call["settings"].worker_timeout == 5
    assert call["isolated"] is isolated
    assert capsysbinary.readouterr().err == b""


@pytest.mark.parametrize("option, value", [
    ("--timeout", "0"), ("--timeout", "-1"), ("--timeout", "inf"), ("--timeout", "nan"),
    ("--worker-timeout", "0"), ("--worker-timeout", "-0.5"), ("--worker-timeout", "inf"),
    ("--worker-timeout", "nan"), ("--memory-mb", "0"), ("--memory-mb", "-1"),
])
def test_invalid_limits_fail_as_invalid_settings(extract_calls, capsysbinary, option, value):
    assert cli.main(["input.pdf", option, value]) == 1
    captured = capsysbinary.readouterr()
    assert json.loads(captured.err) == {"ok": False, "error": {"code": "invalid_settings"}}
    assert captured.out == b""
    assert extract_calls == []


def test_invalid_limit_fails_before_the_password_prompt(monkeypatch, extract_calls, capsysbinary):
    def prompt(_text):
        raise AssertionError("prompted for a password")

    monkeypatch.setattr(cli.getpass, "getpass", prompt)
    assert cli.main(["input.pdf", "--ask-password", "--timeout", "0"]) == 1
    assert json.loads(capsysbinary.readouterr().err) == {"ok": False, "error": {"code": "invalid_settings"}}


@pytest.mark.parametrize("value", ["1.5", "inf"])
def test_non_integer_memory_limit_is_a_usage_error(extract_calls, capsysbinary, value):
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["input.pdf", "--memory-mb", value])
    assert exit_info.value.code == 2
    assert extract_calls == []


@pytest.mark.parametrize("error, code", [
    (TimeoutError("isolation_timeout"), "isolation_timeout"),
    (TimeoutError("worker_timeout"), "worker_timeout"),
    (RuntimeError("worker_process_failed"), "worker_process_failed"),
    (ValueError("worker_result_invalid"), "worker_result_invalid"),
    (RuntimeError("asset_budget_unavailable"), "asset_budget_unavailable"),
    (RuntimeError(r"engine failed on C:\private\upload.pdf"), "pdf_extraction_failed"),
    (PermissionError(13, "Permission denied", r"C:\private\output"), "pdf_extraction_failed"),
])
def test_errors_are_reported_as_codes_only(monkeypatch, capsysbinary, error, code):
    def failing(*_args, **_kwargs):
        raise error

    monkeypatch.setattr(cli, "extract", failing)
    assert cli.main(["input.pdf"]) == 1
    captured = capsysbinary.readouterr()
    assert json.loads(captured.err) == {"ok": False, "error": {"code": code}}
    assert captured.out == b""
    assert b"private" not in captured.err


def _real_pdf():
    path = cached("web-real-corpus", REAL_PDF)
    assert hashlib.sha256(path.read_bytes()).hexdigest() == REAL_SHA256
    return path


def test_timeout_runs_a_real_document_isolated_with_the_same_text(monkeypatch, capsysbinary):
    path = _real_pdf()
    seen = []
    real_extract = cli.extract

    def recording(*args, **kwargs):
        seen.append((kwargs["isolated"], kwargs["settings"].isolation_timeout))
        return real_extract(*args, **kwargs)

    monkeypatch.setattr(cli, "extract", recording)
    assert cli.main([str(path), "--format", "text", "--ocr", "off"]) == 0
    direct = capsysbinary.readouterr()
    assert cli.main([str(path), "--format", "text", "--ocr", "off", "--timeout", "60"]) == 0
    isolated = capsysbinary.readouterr()
    assert seen == [(False, 60), (True, 60)]
    assert direct.err == isolated.err == b""
    assert direct.out.strip()
    assert isolated.out == direct.out


def test_timeout_alone_enforces_the_isolation_deadline(capsysbinary):
    # No child process can open, parse and report a PDF within a millisecond.
    assert cli.main([str(_real_pdf()), "--ocr", "off", "--timeout", "0.001"]) == 1
    captured = capsysbinary.readouterr()
    assert json.loads(captured.err) == {"ok": False, "error": {"code": "isolation_timeout"}}
    assert captured.out == b""
