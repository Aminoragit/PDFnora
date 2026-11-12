# SPDX-License-Identifier: Apache-2.0
"""Pipe/lifetime fault injection with unchanged real PDF and result bytes."""

import hashlib
import json
from pathlib import Path
import sys
import time

import pytest
import sailing_pdf
from sailing_pdf import _isolated, _process, extraction
from cache_files import cached

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def actual_files():
    pdf = cached("web-real-corpus/tempo-paired.pdf")
    result = ROOT / "docs/web-real-worker-result-reference.json"
    assert hashlib.sha256(pdf.read_bytes()).hexdigest() == (
        "628567964c4cec8c36fc1fe2a9d10de6321b9a7dbaffd9563bdea7a03caccee7"
    )
    assert hashlib.sha256(result.read_bytes()).hexdigest() == (
        "418a2286c178614c74cddb1bde76c3e3c5c109c6424aa50a9f7b679c29f7bdab"
    )
    return pdf, result


def test_bounded_process_reads_output_while_sending_real_pdf_bytes(actual_files):
    pdf, result = actual_files
    # The child fills stdout before reading stdin: both pipes exceed OS capacity.
    script = (
        "import hashlib,pathlib,sys;"
        "reply=pathlib.Path(sys.argv[1]).read_bytes();"
        "sys.stdout.buffer.write(reply);sys.stdout.buffer.flush();"
        "data=sys.stdin.buffer.read();"
        "assert hashlib.sha256(data).hexdigest()==sys.argv[2]"
    )
    code, output = _process.run_bounded(
        [sys.executable, "-c", script, str(result), hashlib.sha256(pdf.read_bytes()).hexdigest()],
        pdf.read_bytes(), timeout=3, max_bytes=result.stat().st_size, memory_mb=128,
    )
    assert code == 0 and output == result.read_bytes()


def test_parallel_worker_eof_does_not_skip_exit_deadline(actual_files, monkeypatch, tmp_path):
    pdf, reference = actual_files
    decoded = _isolated._decode_result(
        json.loads(reference.read_text(encoding="utf-8"))["result"], sailing_pdf.Settings(),
    )
    payload = tmp_path / "actual-result.json"
    payload.write_text(json.dumps(dict(status="ok", result=json.loads(decoded.to_json()),
                                      created=[], pixels=0, images=0)), encoding="utf-8")
    launch = extraction.subprocess.Popen
    processes = []
    script = (
        "import os,pathlib,pickle,sys,time;pickle.load(sys.stdin.buffer);"
        "sys.stdout.buffer.write(pathlib.Path(sys.argv[1]).read_bytes());"
        "sys.stdout.buffer.flush();os.close(1);time.sleep(1.5);os._exit(0)"
    )

    def start(_command, **kwargs):
        process = launch([sys.executable, "-c", script, str(payload)], **kwargs)
        processes.append(process)
        return process

    monkeypatch.setattr(extraction.subprocess, "Popen", start)
    started = time.monotonic()
    try:
        with sailing_pdf.open(pdf, settings=sailing_pdf.Settings(ocr="off", worker_timeout=.4)) as document:
            with pytest.raises(TimeoutError, match="^worker_timeout$"):
                extraction._run_workers(document, 2, 96, None, False, False, False)
        assert time.monotonic() - started < 1.4
        assert len(processes) == 2 and all(p.poll() is not None for p in processes)
        assert all(p.stdin.closed and p.stdout.closed for p in processes)
    finally:
        for process in processes:
            if process.poll() is None:
                process.kill()
            process.wait()


def test_partial_worker_launch_failure_reaps_started_process(actual_files, monkeypatch):
    pdf, _reference = actual_files
    launch = extraction.subprocess.Popen
    processes = []

    def start(_command, **kwargs):
        if processes:
            raise OSError("injected second worker start failure")
        process = launch([sys.executable, "-c", "import time;time.sleep(5)"], **kwargs)
        processes.append(process)
        return process

    monkeypatch.setattr(extraction.subprocess, "Popen", start)
    try:
        with sailing_pdf.open(pdf, settings=sailing_pdf.Settings(ocr="off", worker_timeout=1)) as document:
            with pytest.raises(OSError, match="injected second worker"):
                extraction._run_workers(document, 2, 96, None, False, False, False)
        assert len(processes) == 1 and processes[0].poll() is not None
        assert processes[0].stdin.closed and processes[0].stdout.closed
    finally:
        for process in processes:
            if process.poll() is None:
                process.kill()
            process.wait()
            process.stdin.close()
            process.stdout.close()


def test_worker_timeout_reaps_grandchildren(actual_files, monkeypatch, tmp_path):
    import psutil

    pdf, _reference = actual_files
    marker = tmp_path / "grandchildren.json"
    launch = extraction.subprocess.Popen
    processes = []
    descendant = "import time;time.sleep(10)"
    script = (
        "import json,pathlib,pickle,subprocess,sys,time;pickle.load(sys.stdin.buffer);"
        "child=subprocess.Popen([sys.executable,'-c',sys.argv[2]],"
        "creationflags=subprocess.CREATE_NO_WINDOW if sys.platform=='win32' else 0);"
        "pathlib.Path(sys.argv[1]).write_text(json.dumps(child.pid));time.sleep(10)"
    )

    def start(_command, **kwargs):
        target = marker.with_name(str(len(processes)) + marker.name)
        process = launch([sys.executable, "-c", script, str(target), descendant], **kwargs)
        processes.append((process, target))
        return process

    monkeypatch.setattr(extraction.subprocess, "Popen", start)
    try:
        with sailing_pdf.open(pdf, settings=sailing_pdf.Settings(ocr="off", worker_timeout=.8)) as document:
            with pytest.raises(TimeoutError, match="^worker_timeout$"):
                extraction._run_workers(document, 2, 96, None, False, False, False)
        assert len(processes) == 2
        for parent, target in processes:
            assert parent.poll() is not None and target.is_file()
            pid = json.loads(target.read_text())
            try:
                process = psutil.Process(pid)
                process.wait(timeout=2)
            except psutil.NoSuchProcess:
                pass
            assert parent.stdin.closed and parent.stdout.closed
    finally:
        for parent, target in processes:
            if parent.poll() is None:
                parent.kill()
            parent.wait()
            if target.is_file():
                try:
                    child = psutil.Process(json.loads(target.read_text()))
                    child.kill()
                    child.wait(timeout=2)
                except psutil.NoSuchProcess:
                    pass


def test_real_single_page_worker_result_matches_direct_api():
    manifest = json.loads((ROOT / "docs/web-real-xfa-corpus.json").read_text(encoding="utf-8"))
    source = next(s for s in manifest["sources"] if "ircc" in s["id"])
    path = cached("web-real-corpus", source["filename"])
    assert hashlib.sha256(path.read_bytes()).hexdigest() == source["sha256"]
    settings = sailing_pdf.Settings(ocr="off", worker_timeout=5)
    with sailing_pdf.open(path, settings=settings) as document:
        # One real page is enough to compare worker serialization and lifecycle;
        # the second worker legitimately has no assigned pages.
        assert len(document) == 1
        expected = document[0].extract()
        result = extraction._run_workers(document, 2, 96, None, False, False, True)
    assert result == [expected]


def test_output_limit_stops_both_pipe_directions(actual_files):
    pdf, reference = actual_files
    script = (
        "import pathlib,sys;sys.stdout.buffer.write(pathlib.Path(sys.argv[1]).read_bytes());"
        "sys.stdout.buffer.flush();sys.stdin.buffer.read()"
    )
    started = time.monotonic()
    with pytest.raises(ValueError, match="^output_limit_exceeded$"):
        _process.run_bounded([sys.executable, "-c", script, str(reference)], pdf.read_bytes(),
                             timeout=3, max_bytes=64, memory_mb=128)
    assert time.monotonic() - started < 2


def test_parallel_output_overflow_rolls_back_worker_assets(actual_files, monkeypatch, tmp_path):
    pdf, reference = actual_files
    poster = ROOT / "docs/assets/tempo-poster-pdf-original.png"
    assert hashlib.sha256(poster.read_bytes()).hexdigest() == (
        "0f1ca706a12d551a1b21a2af991f5d8b4d7ced7e69f06f7b3e21ce6d1589070b"
    )
    output = tmp_path / "parent" / "output"
    launch = extraction.subprocess.Popen
    processes = []
    script = (
        "import pathlib,pickle,sys;job=pickle.load(sys.stdin.buffer);"
        "name='page-%04d.png'%(job['pages'][0]+1);"
        "(pathlib.Path(job['directory'])/name).write_bytes(pathlib.Path(sys.argv[2]).read_bytes());"
        "sys.stdout.buffer.write(pathlib.Path(sys.argv[1]).read_bytes());sys.stdout.buffer.flush()"
    )

    def start(_command, **kwargs):
        process = launch([sys.executable, "-c", script, str(reference), str(poster)], **kwargs)
        processes.append(process)
        return process

    monkeypatch.setattr(extraction.subprocess, "Popen", start)
    with pytest.raises(ValueError, match="^output_limit_exceeded$"):
        sailing_pdf.extract(pdf, output, workers=2, render_pages=False,
                            settings=sailing_pdf.Settings(ocr="off", max_json_bytes=1000, worker_timeout=3))
    assert len(processes) == 2 and all(p.poll() is not None for p in processes)
    assert all(p.stdin.closed and p.stdout.closed for p in processes)
    assert not output.exists() and not output.parent.exists()


def test_parallel_cancel_reaps_all_started_workers_and_removes_empty_output(actual_files, monkeypatch, tmp_path):
    pdf, _reference = actual_files
    output = tmp_path / "parent" / "output"
    launch = extraction.subprocess.Popen
    processes = []

    def start(_command, **kwargs):
        process = launch([sys.executable, "-c", "import time;time.sleep(5)"], **kwargs)
        processes.append(process)
        return process

    def cancelled(*_args, **_kwargs):
        raise KeyboardInterrupt("injected cancellation")

    monkeypatch.setattr(extraction.subprocess, "Popen", start)
    monkeypatch.setattr(extraction, "wait", cancelled)
    with pytest.raises(KeyboardInterrupt, match="^injected cancellation$"):
        sailing_pdf.extract(pdf, output, workers=2, render_pages=False,
                            settings=sailing_pdf.Settings(ocr="off", worker_timeout=1))
    assert len(processes) == 2 and all(p.poll() is not None for p in processes)
    assert all(p.stdin.closed and p.stdout.closed for p in processes)
    assert not output.exists() and not output.parent.exists()


def test_worker_read_error_unblocks_large_input_writer(actual_files, monkeypatch, tmp_path):
    pdf, _reference = actual_files
    launch = extraction.subprocess.Popen
    processes = []
    output = tmp_path / "output"

    class FailedRead:
        def __init__(self, stream):
            self.stream = stream

        def read1(self, _size):
            raise OSError("injected worker pipe read failure")

        @property
        def closed(self):
            return self.stream.closed

        def close(self):
            self.stream.close()

    def start(_command, **kwargs):
        process = launch([sys.executable, "-c", "import time;time.sleep(5)"], **kwargs)
        process.stdout = FailedRead(process.stdout)
        processes.append(process)
        return process

    monkeypatch.setattr(extraction.subprocess, "Popen", start)
    started = time.monotonic()
    with pytest.raises(OSError, match="^injected worker pipe read failure$"):
        sailing_pdf.extract(pdf.read_bytes(), output, workers=2, render_pages=False,
                            settings=sailing_pdf.Settings(ocr="off", worker_timeout=2))
    assert time.monotonic() - started < 2
    assert len(processes) == 2 and all(p.poll() is not None for p in processes)
    assert all(p.stdin.closed and p.stdout.closed for p in processes)
    assert not output.exists()
