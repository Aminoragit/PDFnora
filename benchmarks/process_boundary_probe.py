# SPDX-License-Identifier: Apache-2.0
"""Selected Linux pipe, descendant-deadline and real worker JSON contracts."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def running(pid):
    status = Path(f"/proc/{pid}/stat")
    try:
        # A killed orphan may temporarily be a zombie pending PID1 reaping.
        return status.read_text().rsplit(")", 1)[1].split()[0] not in ("Z", "X")
    except FileNotFoundError:
        return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--skip-duplex", action="store_true",
                        help="Resume later contracts without repeating a passed duplex check")
    args = parser.parse_args()
    assert sys.platform.startswith("linux")
    print(json.dumps(dict(cases=2 if args.skip_duplex else 3, pipe_transfer=not args.skip_duplex, injected_worker_deadline=1,
                          actual_static_page_extractions=2, actual_ocr=0,
                          cpu_affinity=1, container_memory_mb=512, expected_seconds=3)), flush=True)
    affinity = os.sched_getaffinity(0)
    os.sched_setaffinity(0, {min(affinity)})
    import sailing_pdf
    from sailing_pdf import _process, extraction

    pdf = ROOT / ".venv/web-real-corpus/tempo-paired.pdf"
    reference = ROOT / "docs/web-real-worker-result-reference.json"
    assert digest(pdf) == "628567964c4cec8c36fc1fe2a9d10de6321b9a7dbaffd9563bdea7a03caccee7"
    assert digest(reference) == "418a2286c178614c74cddb1bde76c3e3c5c109c6424aa50a9f7b679c29f7bdab"
    reports = []
    script = ("import pathlib,sys;sys.stdout.buffer.write(pathlib.Path(sys.argv[1]).read_bytes());"
              "sys.stdout.buffer.flush();data=sys.stdin.buffer.read();assert len(data)==int(sys.argv[2])")
    if not args.skip_duplex:
        code, output = _process.run_bounded(
            [sys.executable, "-c", script, str(reference), str(pdf.stat().st_size)],
            pdf.read_bytes(), timeout=3, max_bytes=reference.stat().st_size,
        )
        assert code == 0 and output == reference.read_bytes()
        reports.append(dict(case="duplex_real_payload", passed=True, input_bytes=pdf.stat().st_size,
                            output_bytes=len(output), output_sha256=digest(reference)))
    with tempfile.TemporaryDirectory(prefix="sailing-process-probe-") as directory:
        launch = extraction.subprocess.Popen
        processes = []
        script = (
            "import pathlib,subprocess,sys,time;sys.stdin.buffer.read();"
            "child=subprocess.Popen([sys.executable,'-c','import time;time.sleep(10)']);"
            "pathlib.Path(sys.argv[1]).write_text(str(child.pid));time.sleep(10)"
        )

        def start(_command, **kwargs):
            marker = Path(directory) / str(len(processes))
            process = launch([sys.executable, "-c", script, str(marker)], **kwargs)
            processes.append((process, marker))
            return process

        extraction.subprocess.Popen = start
        started = time.monotonic()
        try:
            with sailing_pdf.open(pdf, settings=sailing_pdf.Settings(ocr="off", worker_timeout=.6)) as document:
                try:
                    extraction._run_workers(document, 2, 96, None, False, False, False)
                except TimeoutError as error:
                    assert str(error) == "worker_timeout"
                else:
                    raise AssertionError("worker deadline did not fire")
            elapsed = time.monotonic() - started
            assert elapsed < 2
            children = []
            for process, marker in processes:
                assert process.poll() is not None and marker.is_file()
                pid = int(marker.read_text())
                assert not running(pid), f"descendant survived: {pid}"
                assert process.stdin.closed and process.stdout.closed
                children.append(pid)
            reports.append(dict(case="worker_descendant_deadline", passed=True,
                                workers=2, seconds=elapsed, child_pids=children,
                                running_descendants=0, note="Exited/zombie descendants count as not running; this is not a zombie-reaping guarantee"))
        finally:
            extraction.subprocess.Popen = launch
            for process, marker in processes:
                if process.poll() is None:
                    process.kill()
                process.wait()
                if marker.is_file():
                    pid = int(marker.read_text())
                    if running(pid):
                        os.kill(pid, 9)
    path = ROOT / ".venv/web-real-corpus/ircc-imm5257e.pdf"
    assert digest(path) == "0dc03b24e7914a178ad29e2cfae811045835a1d36d7a3c35f040251d0aca562e"
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off", worker_timeout=5)) as document:
        expected = document[0].extract()
        actual = extraction._run_workers(document, 2, 96, None, False, False, True)
    assert actual == [expected]
    reports.append(dict(case="actual_static_page_worker_json", passed=True, pages=1,
                        extractions=2, full_result_equal=True,
                        warnings=expected.diagnostics.warnings, dynamic_xfa_recovered=False))
    evidence = dict(method=__doc__, python=sys.version, platform=sys.platform, cpu_affinity_count=1,
                    engine=sailing_pdf.engine_info(), cases=reports, actual_ocr_calls=0,
                    new_pdf_downloads=0, dummy_pdfs_created=0, actual_native_page_extractions=2,
                    source_sha256={p.name: digest(p) for p in (pdf, reference, path)},
                    runtime_source_sha256={str(p.relative_to(ROOT)).replace("\\", "/"): digest(p)
                                           for p in (ROOT / "sailing_pdf").glob("*") if p.suffix in (".py", ".c")},
                    probe_source_sha256=digest(Path(__file__)), whole_product_complete=False)
    args.output.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(dict(passed=len(reports), actual_ocr=0, actual_native_page_extractions=2)), flush=True)


if __name__ == "__main__":
    main()
