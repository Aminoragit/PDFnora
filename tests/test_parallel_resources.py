# SPDX-License-Identifier: Apache-2.0
"""Worker-group resources on pinned real PDFs: in-memory input reaches workers as one
private file (or one shared, streamed view), the first failure stops the other workers,
and render budgets are checked before any output or worker exists."""

import errno
import hashlib
import json
import math
from pathlib import Path
import pickle
import sys
import time
import tracemalloc

import pytest
import sailing_pdf
from sailing_pdf import _isolated, _process, extraction
from cache_files import cached

ROOT = Path(__file__).resolve().parents[1]
PINNED = {source["filename"]: source["sha256"] for source in json.loads(
    (ROOT / "docs/web-real-corpus.json").read_text(encoding="utf-8"))["sources"] if source.get("sha256")}
ERROR_REPORT = json.dumps({"status": "error", "kind": "ValueError", "code": "char_limit_exceeded"}).encode()
READ_JOB = "import os,pickle,sys,time;pickle.load(sys.stdin.buffer);out=sys.stdout.buffer;"
# Stopped while busy: what it wrote is the start of a success report that never ends.
BUSY = READ_JOB + "out.write(b'{\"status\":\"ok\",\"result\":{\"dpi\":96,');out.flush();time.sleep(10)"


def _disk_full(*_args):
    raise OSError(errno.ENOSPC, "No space left on device")


def _real(name):
    path = cached("web-real-corpus", name)
    assert hashlib.sha256(path.read_bytes()).hexdigest() == PINNED[name]
    return path


@pytest.fixture
def tempo():
    path = _real("tempo-paired.pdf")  # 24 pages, 12 MB
    return path, path.read_bytes()


@pytest.fixture
def sent(monkeypatch):
    """``(job, SHA-256 of the file it names)`` for everything written to a worker's stdin."""
    exchange, jobs = extraction._WorkerOutputs.exchange, []

    def recorded(self, process, job):
        source = pickle.loads(job if isinstance(job, bytes) else job[0])["source"]
        jobs.append((job, hashlib.sha256(source.read_bytes()).hexdigest() if source else None))
        return exchange(self, process, job)

    monkeypatch.setattr(extraction._WorkerOutputs, "exchange", recorded)
    return jobs


@pytest.fixture
def spills(monkeypatch):
    """The private files in-memory input was written to."""
    spill, targets = extraction._spill, []

    def recorded(data, target, check):
        targets.append(target)
        return spill(data, target, check)

    monkeypatch.setattr(extraction, "_spill", recorded)
    return targets


@pytest.fixture
def fake_workers(monkeypatch):
    """``use(*scripts)``: worker k runs ``scripts[k]`` (an exception: its launch fails)."""
    launch, processes = extraction.subprocess.Popen, []

    def use(*scripts):
        def start(_command, **kwargs):
            script = scripts[len(processes)]
            if isinstance(script, BaseException):
                raise script
            process = launch([sys.executable, "-c", script], **kwargs)
            processes.append(process)
            return process

        monkeypatch.setattr(extraction.subprocess, "Popen", start)
        return processes

    yield use
    for process in processes:
        if process.poll() is None:
            process.kill()
        process.wait()


def _reaped(processes):
    return all(p.poll() is not None and p.stdin.closed and p.stdout.closed for p in processes)


@pytest.mark.parametrize("workers", [2, 3])
def test_bytes_input_reaches_workers_as_one_private_file(tempo, sent, workers):
    _path, data = tempo
    with sailing_pdf.open(data, settings=sailing_pdf.Settings(ocr="off")) as document:
        expected = [extraction.extract_page(document, index, 96) for index in range(len(document))]
        assert extraction._run_workers(document, workers, 96, None, False, False, True) == expected
    assert len(sent) == workers
    # Each job is a small pickle naming one complete copy, not 12 MB of bytes per worker.
    assert all(type(job) is bytes and len(job) < 4096 and b"%PDF" not in job for job, _ in sent)
    assert {digest for _job, digest in sent} == {PINNED["tempo-paired.pdf"]}
    (source,) = {pickle.loads(job)["source"] for job, _digest in sent}
    assert source.name == "input.pdf" and source.parent.name.startswith("sailing-pdf-workers-")
    assert not source.exists() and not source.parent.exists()


def test_bytes_export_keeps_input_and_budget_in_one_private_directory(tempo, tmp_path, monkeypatch):
    path, data = tempo
    settings = sailing_pdf.Settings(ocr="off")
    group, private = extraction._run_worker_group, []

    def checked(*args, **kwargs):
        source, budget = kwargs["source"], kwargs["budget_path"]
        assert source.is_file() and budget.is_file() and source.parent == budget.parent
        private.append(source.parent)
        return group(*args, **kwargs)

    monkeypatch.setattr(extraction, "_run_worker_group", checked)
    single = sailing_pdf.extract(path, tmp_path / "one", dpi=36, extract_images=False, settings=settings)
    parallel = sailing_pdf.extract(data, tmp_path / "three", dpi=36, extract_images=False, workers=3,
                                   settings=settings)
    assert parallel.to_dict() == single.to_dict()
    names = sorted(p.name for p in (tmp_path / "one").iterdir())
    assert len(names) == 26 and names == sorted(p.name for p in (tmp_path / "three").iterdir())
    assert all((tmp_path / "one" / n).read_bytes() == (tmp_path / "three" / n).read_bytes() for n in names)
    assert len(private) == 1 and not private[0].exists()


def test_unwritable_spill_streams_one_shared_view(tempo, sent, monkeypatch):
    _path, data = tempo
    targets = []

    def full(data, target, check):
        targets.append(target)
        _disk_full()

    monkeypatch.setattr(extraction, "_spill", full)
    with sailing_pdf.open(data, settings=sailing_pdf.Settings(ocr="off")) as document:
        source = document._source
        expected = [extraction.extract_page(document, index, 96) for index in range(len(document))]
        tracemalloc.start()
        try:
            pages = extraction._run_workers(document, 3, 96, None, False, False, True)
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
    assert pages == expected
    # Not one copy in the parent: pickled jobs used to take three times the PDF size here.
    assert peak < len(data)
    assert len(sent) == 3
    for (header, view), _digest in sent:
        job = pickle.loads(header)
        assert len(header) < 4096 and job["source"] is None and job["source_size"] == len(data)
        assert view is sent[0][0][1] and view.obj is source and view.nbytes == len(data)
    assert not targets[0].parent.exists()


@pytest.mark.parametrize("error", [OSError, TimeoutError, KeyboardInterrupt])
def test_interrupted_spill_removes_its_partial_copy(tempo, tmp_path, error):
    _path, data = tempo
    target, checks = tmp_path / "input.pdf", []

    def check():
        checks.append(True)
        if len(checks) == 3:
            raise error("injected after two chunks")

    with pytest.raises(error, match="^injected after two chunks$"):
        extraction._spill(data, target, check)
    assert len(checks) == 3 and not target.exists()
    target.write_bytes(b"another writer")  # Exclusive creation: never written or removed.
    with pytest.raises(FileExistsError):
        extraction._spill(data, target, lambda: None)
    assert target.read_bytes() == b"another writer"


def test_spill_counts_against_worker_timeout(tempo, monkeypatch):
    _path, data = tempo
    spill, checks, targets = extraction._spill, [], []

    def slow_disk(data, target, check):
        targets.append(target)

        def paced():
            checks.append(True)
            check()
            time.sleep(.05)  # The whole copy would take far longer than the timeout.
        return spill(data, target, paced)

    monkeypatch.setattr(extraction, "_spill", slow_disk)
    monkeypatch.setattr(extraction.subprocess, "Popen", lambda *_a, **_k: pytest.fail("a worker started"))
    with sailing_pdf.open(data, settings=sailing_pdf.Settings(ocr="off", worker_timeout=.2)) as document:
        with pytest.raises(TimeoutError, match="^worker_timeout$"):
            extraction._run_workers(document, 2, 96, None, False, False, True)
    assert 1 <= len(checks) < len(data) >> 20
    assert not targets[0].exists() and not targets[0].parent.exists()


@pytest.mark.parametrize("missing", [0, 1, None], ids=["complete", "one_byte_short", "header_only"])
def test_worker_reads_exactly_the_streamed_bytes(tempo, missing):
    _path, data = tempo
    settings = sailing_pdf.Settings(ocr="off")
    header = pickle.dumps(dict(source=None, source_size=len(data), password="", settings=settings,
                               pages=[0, 1], dpi=96, render_pages=False, extract_images=False,
                               tables=False, asset_budget=None, deadline=None, directory=None))
    body = data[:len(data) - missing] if missing is not None else b""
    launcher = ("import sys;sys.path.insert(0, {!r});from sailing_pdf._worker import main;main()"
                .format(str(Path(extraction.__file__).resolve().parents[1])))
    code, output = _process.run_bounded([sys.executable, "-c", launcher], header + body,
                                        timeout=60, max_bytes=1 << 24)
    assert code == 0
    status, value = extraction._worker_result(output, settings, expected_pages=[1, 2])
    if missing == 0:
        with sailing_pdf.open(data, settings=settings) as document:
            expected = [extraction.extract_page(document, index, 96, tables=False) for index in (0, 1)]
        assert status == "ok" and value == (expected, [], 0, 0)
    else:
        assert json.loads(output) == {"status": "error", "kind": "RuntimeError", "code": "worker_process_failed"}
        assert status == "error" and type(value) is RuntimeError and str(value) == "worker_process_failed"


@pytest.mark.parametrize("position", [0, 1])
@pytest.mark.parametrize("script, error, code", [
    (f"out.write({ERROR_REPORT!r});out.flush()", ValueError, "char_limit_exceeded"),
    # A complete error report counts, even with a non-zero exit after it.
    (f"out.write({ERROR_REPORT!r});out.flush();os._exit(3)", ValueError, "char_limit_exceeded"),
    ("out.write(b'Fatal Python error: Segmentation fault');out.flush();os._exit(3)",
     RuntimeError, "worker_process_failed"),
    ("os._exit(3)", RuntimeError, "worker_process_failed"),
], ids=["error_report", "error_report_then_exit_3", "not_a_report", "no_output"])
def test_first_failure_stops_the_other_workers(tempo, fake_workers, position, script, error, code):
    path, _data = tempo
    scripts = [BUSY, BUSY]
    scripts[position] = READ_JOB + script
    processes = fake_workers(*scripts)
    started = time.monotonic()
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        # The busy worker would take 10 s, and there is no worker_timeout to end it.
        with pytest.raises(error, match="^" + code + "$"):
            extraction._run_workers(document, 2, 96, None, False, False, False)
    assert time.monotonic() - started < 2
    assert len(processes) == 2 and _reaped(processes)
    if "_exit(3)" in script:
        assert processes[position].returncode == 3


def test_first_failure_also_unblocks_a_streaming_writer(tempo, fake_workers, monkeypatch):
    _path, data = tempo
    monkeypatch.setattr(extraction, "_spill", _disk_full)
    processes = fake_workers(READ_JOB + f"out.write({ERROR_REPORT!r});out.flush()", BUSY)
    started = time.monotonic()
    with sailing_pdf.open(data, settings=sailing_pdf.Settings(ocr="off")) as document:
        # The busy worker never reads the 12 MB after its job: its writer waits on a full pipe.
        with pytest.raises(ValueError, match="^char_limit_exceeded$"):
            extraction._run_workers(document, 2, 96, None, False, False, False)
    assert time.monotonic() - started < 2
    assert len(processes) == 2 and _reaped(processes)


def test_output_limit_is_not_taken_for_a_worker_failure(tempo, fake_workers):
    path, _data = tempo
    processes = fake_workers(READ_JOB + "out.write(b'x' * 65536);out.flush()", BUSY)
    started = time.monotonic()
    settings = sailing_pdf.Settings(ocr="off", max_json_bytes=1000)
    with sailing_pdf.open(path, settings=settings) as document:
        with pytest.raises(ValueError, match="^output_limit_exceeded$"):
            extraction._run_workers(document, 2, 96, None, False, False, False)
    assert time.monotonic() - started < 2
    assert len(processes) == 2 and _reaped(processes)


@pytest.mark.parametrize("failure", ["worker_error", "timeout", "interrupt", "launch"])
def test_private_directory_is_removed_on_every_failure(tempo, tmp_path, monkeypatch, fake_workers,
                                                       spills, failure):
    _path, data = tempo
    load = "import pathlib,pickle,sys,time;job=pickle.load(sys.stdin.buffer);out=pathlib.Path(job['directory'])\n"
    # Leaves a page file in the export directory, then works on for 10 s.
    writing = load + "(out/('page-%04d.png'%(job['pages'][0]+1))).write_bytes(b'partial');time.sleep(10)"
    # Fails only once the other worker's file is there: the parent must remove that file.
    failing = load + ("for _ in range(500):\n    if (out/'page-0002.png').exists(): break\n    time.sleep(.01)\n"
                      "code='char_limit_exceeded' if (out/'page-0002.png').exists() else 'file_missing'\n"
                      "sys.stdout.buffer.write(('{\"status\":\"error\",\"kind\":\"ValueError\",\"code\":\"%s\"}'"
                      "%code).encode());sys.stdout.buffer.flush()")
    processes = fake_workers(failing if failure == "worker_error" else writing,
                             OSError("injected launch failure") if failure == "launch" else writing)
    if failure == "interrupt":
        def interrupted(futures, timeout=None):
            raise KeyboardInterrupt("injected interrupt")

        monkeypatch.setattr(extraction, "wait", interrupted)
    error, message = {"worker_error": (ValueError, "^char_limit_exceeded$"),
                      "timeout": (TimeoutError, "^worker_timeout$"),
                      "interrupt": (KeyboardInterrupt, "^injected interrupt$"),
                      "launch": (OSError, "^injected launch failure$")}[failure]
    output = tmp_path / "output"
    settings = sailing_pdf.Settings(ocr="off", worker_timeout=1 if failure == "timeout" else None)
    with pytest.raises(error, match=message):
        sailing_pdf.extract(data, output, workers=2, render_pages=False, settings=settings)
    assert len(spills) == 1 and not spills[0].parent.exists()
    assert not output.exists()  # with the files the stopped workers had written
    assert len(processes) == (1 if failure == "launch" else 2) and _reaped(processes)


@pytest.mark.parametrize("workers", [1, 2])
def test_render_budget_fails_before_any_output_or_worker(tmp_path, monkeypatch, workers):
    path = _real("nasa-eclipse.pdf")  # 47 pages
    monkeypatch.setattr(extraction, "extract_page", lambda *_a, **_k: pytest.fail("a page was extracted"))
    monkeypatch.setattr(extraction.subprocess, "Popen", lambda *_a, **_k: pytest.fail("a worker started"))
    output = tmp_path / "new" / "output"
    with pytest.raises(ValueError, match="^total_pixel_limit_exceeded$"):
        sailing_pdf.extract(path, output, workers=workers,
                            settings=sailing_pdf.Settings(ocr="off", max_total_pixels=1000))
    assert not output.exists() and not output.parent.exists()


def test_render_budget_that_exactly_fits_still_exports(tmp_path, monkeypatch):
    path = _real("nasa-eclipse.pdf")
    with sailing_pdf.open(path) as document:
        renders = [math.ceil(width * 36 / 72) * math.ceil(height * 36 / 72)
                   for width, height in (document._pdf.get_page_size(i) for i in range(len(document)))]
    # 46 pages of 720x405 render to 360x203 pixels at 36 DPI. Its one 612x792 page
    # (306x396 pixels) is over max_page_pixels: not rendered, so not counted either.
    limits = dict(ocr="off", max_page_pixels=100_000)
    budget = sum(pixels for pixels in renders if pixels <= limits["max_page_pixels"])
    assert len(renders) == 47 and budget == 46 * 360 * 203
    for workers in (1, 2):
        result = sailing_pdf.extract(path, tmp_path / f"workers-{workers}", dpi=36, extract_images=False,
                                     workers=workers,
                                     settings=sailing_pdf.Settings(max_total_pixels=budget, **limits))
        assert sum(page.width_px * page.height_px for page in result.pages if page.image_path) == budget
        assert [page.number for page in result.pages if not page.image_path] == [
            number for number, pixels in enumerate(renders, 1) if pixels > limits["max_page_pixels"]]
        assert all("page_not_rendered" in page.diagnostics.warnings
                   for page in result.pages if not page.image_path)
    monkeypatch.setattr(extraction, "extract_page", lambda *_a, **_k: pytest.fail("a page was extracted"))
    output = tmp_path / "one-pixel-short"
    with pytest.raises(ValueError, match="^total_pixel_limit_exceeded$"):
        sailing_pdf.extract(path, output, dpi=36, extract_images=False,
                            settings=sailing_pdf.Settings(max_total_pixels=budget - 1, **limits))
    assert not output.exists()


def test_isolated_bytes_input_reaches_the_child_as_a_private_file(tempo, tmp_path, monkeypatch):
    _path, data = tempo
    settings = sailing_pdf.Settings(ocr="off")
    bounded, jobs = _isolated.run_bounded, []

    def recorded(command, payload, **kwargs):
        job = pickle.loads(payload)
        # A path to one private copy, read lazily within the child's memory limit.
        assert len(payload) < 4096 and job["source"].name == "input.pdf"
        assert hashlib.sha256(job["source"].read_bytes()).hexdigest() == PINNED["tempo-paired.pdf"]
        assert job["output_dir"] == job["source"].parent / "output" and not job["output_dir"].exists()
        jobs.append(job)
        return bounded(command, payload, **kwargs)

    monkeypatch.setattr(_isolated, "run_bounded", recorded)
    isolated = sailing_pdf.extract_isolated(data, tmp_path / "isolated", dpi=36, extract_images=False,
                                            settings=settings)
    direct = sailing_pdf.extract(data, tmp_path / "direct", dpi=36, extract_images=False, settings=settings)
    assert isolated.to_dict() == direct.to_dict()
    names = sorted(p.name for p in (tmp_path / "direct").iterdir())
    assert len(names) == 26 and names == sorted(p.name for p in (tmp_path / "isolated").iterdir())
    assert all((tmp_path / "direct" / n).read_bytes() == (tmp_path / "isolated" / n).read_bytes()
               for n in names)
    assert len(jobs) == 1 and not jobs[0]["source"].parent.exists()


def test_isolated_spill_failure_still_sends_the_bytes(tempo, monkeypatch):
    _path, data = tempo
    settings = sailing_pdf.Settings(ocr="off")
    bounded, sources = _isolated.run_bounded, []

    def recorded(command, payload, **kwargs):
        sources.append(pickle.loads(payload)["source"])
        return bounded(command, payload, **kwargs)

    monkeypatch.setattr(extraction, "_spill", _disk_full)
    monkeypatch.setattr(_isolated, "run_bounded", recorded)
    result = sailing_pdf.extract_isolated(data, settings=settings)
    assert result.to_dict() == sailing_pdf.extract(data, settings=settings).to_dict()
    assert sources == [data]
