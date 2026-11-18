# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import io
import sys
import time

import pytest

import sailing_pdf
from sailing_pdf import Settings
from sailing_pdf._process import run_bounded
from builders import EMULATED, paper, ruled_table


@pytest.mark.parametrize("kind", ["path", "bytes", "stream"])
def test_isolation_matches_native_and_never_opens_pdf_in_parent(pdf, monkeypatch, kind):
    paper(pdf)
    expected = sailing_pdf.extract(pdf).to_dict()
    source = pdf if kind == "path" else pdf.read_bytes() if kind == "bytes" else io.BytesIO(pdf.read_bytes())
    monkeypatch.setattr(sailing_pdf.document, "open_pdf", lambda *a: pytest.fail("parent parsed PDF"))
    assert sailing_pdf.extract(source, isolated=True).to_dict() == expected


def test_isolated_export_matches_and_preserves_existing_files(pdf, tmp_path):
    ruled_table(pdf)
    normal, safe = tmp_path / "normal", tmp_path / "safe"
    assert sailing_pdf.extract(pdf, normal).to_dict() == sailing_pdf.extract_isolated(pdf, safe).to_dict()
    assert sorted(p.name for p in normal.iterdir()) == sorted(p.name for p in safe.iterdir())
    for path in normal.iterdir():
        assert path.read_bytes() == (safe / path.name).read_bytes()
    with pytest.raises(ValueError, match="output_directory_not_empty"):
        sailing_pdf.extract_isolated(pdf, safe)


def test_isolation_timeout_is_forced_even_for_one_page(pdf, tmp_path):
    paper(pdf)
    output = tmp_path / "absent"
    start = time.monotonic()
    with pytest.raises(TimeoutError, match="^isolation_timeout$"):
        sailing_pdf.extract(pdf, output, isolated=True, settings=Settings(isolation_timeout=0.001))
    assert time.monotonic() - start < 10
    assert not output.exists()


def test_invalid_pdf_reports_only_error_code(tmp_path):
    secret = b"private PDF content, not a PDF"
    with pytest.raises(ValueError, match="^pdf_open_failed$"):
        sailing_pdf.extract_isolated(secret)


def test_bounded_pipe_rejects_output_and_stops_process():
    with pytest.raises(ValueError, match="^output_limit_exceeded$"):
        run_bounded([sys.executable, "-c", "import sys;sys.stdout.buffer.write(b'x'*1000000)"],
                    b"", timeout=10, max_bytes=100)


def test_closed_stdout_is_still_subject_to_deadline():
    script = "import os,time;os.close(1);time.sleep(30)"
    start = time.monotonic()
    with pytest.raises(TimeoutError, match="^process_timeout$"):
        run_bounded([sys.executable, "-c", script], b"", timeout=0.1, max_bytes=100)
    assert time.monotonic() - start < 5


def test_isolated_output_budget(pdf, tmp_path):
    paper(pdf)
    output = tmp_path / "absent"
    with pytest.raises(ValueError, match="^output_limit_exceeded$"):
        sailing_pdf.extract_isolated(pdf, output, settings=Settings(max_json_bytes=100))
    assert not output.exists()


@pytest.mark.parametrize("nested", [False, True])
def test_process_tree_is_killed_at_deadline(tmp_path, nested):
    marker = tmp_path / "orphan-finished"
    child = "import time,pathlib;time.sleep(1);pathlib.Path(" + repr(str(marker)) + ").touch()"
    if nested:
        script = ("import os,sys;from sailing_pdf._process import run_bounded;"
                  "os.environ['_SAILING_PDF_GROUP']=str(os.getpgrp()) if os.name!='nt' else '';"
                  "run_bounded([sys.executable,'-c'," + repr(child) + "],b'',timeout=10,max_bytes=100)")
    else:
        script = "import subprocess,sys,time;subprocess.Popen([sys.executable,'-c'," + repr(child) + "]);time.sleep(30)"
    with pytest.raises(TimeoutError, match="^process_timeout$"):
        run_bounded([sys.executable, "-c", script], b"", timeout=0.5, max_bytes=100)
    time.sleep(1.1)
    assert not marker.exists()


@pytest.mark.skipif(sys.platform == "darwin", reason="macOS cannot limit the address space")
@pytest.mark.skipif(EMULATED, reason="qemu-user ignores RLIMIT_AS of the emulated process")
def test_memory_budget_is_enforced():
    script = ("from sailing_pdf._process import child_limits;child_limits(64,10);"
              "data=bytearray(256*1024*1024);print('unbounded')")
    code, output = run_bounded([sys.executable, "-c", script], b"", timeout=10,
                               max_bytes=100, memory_mb=64)
    assert code != 0 and b"unbounded" not in output
