# SPDX-License-Identifier: Apache-2.0
"""Prepare a current-source Linux wheel, then probe installed OCR without network.

Run only in the selected disposable Linux container; paths are explicit mounts.
prepare performs package installation. probe performs two selected page runs.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run(command, *, env=None, timeout=120):
    process = subprocess.run(command, env=env, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, timeout=timeout)
    print(process.stdout.decode("utf-8", errors="replace")[-6000:], flush=True)
    if process.returncode:
        raise RuntimeError("probe_command_failed:" + str(process.returncode))


def prepare(source, work):
    if (work / "project").exists() or (work / "site/sailing_pdf").exists():
        raise RuntimeError("probe_preparation_destination_already_exists")
    project = work / "project"
    project.mkdir()
    for name in ("setup.py", "pyproject.toml", "README.md", "MANIFEST.in", "LICENSE", "NOTICE", "THIRD_PARTY_NOTICES.md"):
        shutil.copyfile(source / name, project / name)
    shutil.copytree(source / "sailing_pdf", project / "sailing_pdf",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyd", "*.dll", "*.so", "*.dylib"))
    run([sys.executable, "-m", "pip", "install", "--no-cache-dir", "--only-binary=:all:",
         "--target", str(work / "site"), "Pillow==12.3.0", "pypdfium2==5.14.0", "tesserocr==2.12.0"])
    run([sys.executable, "-m", "pip", "wheel", "--no-cache-dir", "--no-deps",
         "--wheel-dir", str(work / "wheels"), str(project)])
    wheels = list((work / "wheels").glob("sailing_pdf-*.whl"))
    if len(wheels) != 1:
        raise RuntimeError("probe_wheel_count_invalid")
    run([sys.executable, "-m", "pip", "install", "--no-index", "--no-deps",
         "--target", str(work / "site"), str(wheels[0])])
    evidence = dict(python=sys.version, platform=sys.platform, wheel=wheels[0].name,
                    wheel_sha256=digest(wheels[0]), source_files_sha256={
                        str(p.relative_to(project)): digest(p)
                        for p in project.rglob("*") if p.is_file() and "egg-info" not in str(p)
                        and "build/" not in str(p) and p.suffix in (".py", ".c", ".traineddata")},
                    dependency_versions={"Pillow": "12.3.0", "pypdfium2": "5.14.0", "tesserocr": "2.12.0"},
                    build_compiler_available=shutil.which("gcc") is not None,
                    note="Installation/build only, not an OCR or platform-wide correctness result")
    (work / "prepare.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")


def probe(source, work):
    site = work / "site"
    sys.path.insert(0, str(site))
    os.environ["PYTHONPATH"] = str(site)
    import sailing_pdf
    from sailing_pdf import _ocr, _ocr_runtime
    from importlib.metadata import version

    assert Path(sailing_pdf.__file__).is_relative_to(site)
    assert not shutil.which("tesseract"), "probe must not fall back to a system executable"
    model_dir = Path(_ocr_runtime.TESSDATA)
    models = {name: dict(bytes=(model_dir / (name + ".traineddata")).stat().st_size,
                        sha256=digest(model_dir / (name + ".traineddata"))) for name in ("eng", "kor")}
    assert models["eng"]["sha256"] == "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2"
    assert all(models[name]["sha256"] == digest(source / "sailing_pdf/tessdata" / (name + ".traineddata")) for name in models)
    cases = [("nist-handbook.pdf", 41, "eng", "journals"),
             ("kdi-outlook.pdf", 113, "kor+eng", "소비자물가")]
    korean_source = json.loads((source / "docs/web-real-korean-list-before.json").read_text(encoding="utf-8"))["source"]
    cases[1] = (korean_source["filename"], 113, "kor+eng", "소비자물가")
    expected_pdf = {"nist-handbook.pdf": "2274bff0b4707f762948f5277eeb2bc2c008f60d66421dd38209bdd1e72fbf41",
                    korean_source["filename"]: korean_source["sha256"]}
    reports = []
    affinity = os.sched_getaffinity(0)
    os.sched_setaffinity(0, {min(affinity)})
    actual_run = _ocr.run_bounded
    for filename, page_number, language, expected_word in cases:
        path = source / ".venv/web-real-corpus" / filename
        assert digest(path) == expected_pdf[filename]
        calls = []

        def recognize(command, payload, **kwargs):
            from PIL import Image
            import io
            with Image.open(io.BytesIO(payload)) as frames:
                count = frames.n_frames
            assert not calls and count == 1, "one model frame per selected language case"
            assert command[:2] == [sys.executable, str(site / "sailing_pdf/_tesseract.py")]
            started = time.perf_counter()
            code, output = actual_run(command, payload, **kwargs)
            calls.append(dict(command=command, frames=count, code=code,
                              seconds=time.perf_counter() - started,
                              tsv=output.decode("utf-8-sig", errors="replace")))
            return code, output

        _ocr.run_bounded = recognize
        started = time.perf_counter()
        with sailing_pdf.open(path, settings=sailing_pdf.Settings(
            ocr="force", ocr_languages=language, ocr_refine=False, ocr_timeout=15,
        )) as document:
            result = document[page_number - 1].extract()
        normalized = "".join(result.text.split())
        assert expected_word in normalized, (filename, result.text[:300])
        assert calls and calls[0]["code"] == 0 and _ocr_runtime._native_unavailable is False
        reports.append(dict(source=filename, input_sha256=expected_pdf[filename], page=page_number,
                            language=language, text=result.text, warnings=result.diagnostics.warnings,
                            calls=calls, seconds=time.perf_counter() - started,
                            source_dpi=None, expected_word=expected_word))
        (work / "probe-partial.json").write_text(json.dumps(reports, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    evidence = dict(method="Clean installed current-source wheel in Linux x64 container; native tesserocr only, no external executable; network disabled by container invocation; one selected actual page/frame per language case.",
                    python=sys.version, platform=sys.platform, package_path=str(sailing_pdf.__file__),
                    cpu_affinity_count=len(os.sched_getaffinity(0)),
                    engine_info=sailing_pdf.engine_info(), models=models,
                    dependencies={name: version(name) for name in ("Pillow", "pypdfium2", "tesserocr")},
                    cases=reports, actual_ocr_calls=2, actual_ocr_frames=2,
                    whole_document_accuracy_proven=False)
    (work / "probe.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(dict(cases=len(reports), native_ocr_calls=2, frames=2,
                         engine=evidence["engine_info"])), flush=True)


def contracts(source, work):
    site = work / "site"
    sys.path.insert(0, str(site))
    os.environ["PYTHONPATH"] = str(site)
    import sailing_pdf
    from sailing_pdf._process import run_bounded

    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    assert Path(sailing_pdf.__file__).is_relative_to(site)
    evidence = dict(method="Selected Linux installed-wheel native/isolated API and process-boundary controls. No new OCR. Not a complete OS/ABI matrix.",
                    engine_info=sailing_pdf.engine_info(), cpu_affinity_count=1, cases=[])

    def record(name, **data):
        evidence["cases"].append(dict(name=name, passed=True, **data))
        (work / "contracts.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    reference = json.loads((source / "docs/web-real-korean-connectors-after.json").read_text(encoding="utf-8"))
    origin = json.loads((source / "docs/web-real-korean-list-before.json").read_text(encoding="utf-8"))["source"]
    path = source / ".venv/web-real-corpus" / origin["filename"]
    assert digest(path) == origin["sha256"]
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document[112]
        result = page.extract()
        assert result.text == reference["text"]
        words = page.get_text("words")
        assert len(words) == 151
    record("native_korean_content", source_sha256=origin["sha256"], page=113,
           text_sha256=hashlib.sha256(result.text.encode()).hexdigest(), words=151)
    path = source / ".venv/web-real-corpus/ircc-imm5257e.pdf"
    expected_hash = "0dc03b24e7914a178ad29e2cfae811045835a1d36d7a3c35f040251d0aca562e"
    assert digest(path) == expected_hash
    settings = sailing_pdf.Settings(ocr="off", isolation_timeout=10)
    direct = sailing_pdf.extract(path, settings=settings, render_pages=False, extract_images=False)
    isolated = sailing_pdf.extract_isolated(path, settings=settings, render_pages=False, extract_images=False)
    assert direct.to_dict() == isolated.to_dict()
    assert isolated.pages[0].diagnostics.kind == "unsupported_xfa"
    record("direct_isolated_static_fallback", source_sha256=expected_hash, pages=1,
           same_complete_result=True, dynamic_xfa_recovered=False)
    pid_path = work / "selected-grandchild.pid"
    if pid_path.exists():
        raise RuntimeError("unexpected_existing_probe_pid_file")
    script = ("import subprocess,sys,time,pathlib;"
              "child=subprocess.Popen([sys.executable,'-c','import time;time.sleep(30)']);"
              "pathlib.Path(" + repr(str(pid_path)) + ").write_text(str(child.pid));time.sleep(30)")
    started = time.perf_counter()
    try:
        run_bounded([sys.executable, "-c", script], b"", timeout=1, max_bytes=100)
        raise AssertionError("process deadline was not enforced")
    except TimeoutError as error:
        assert str(error) == "process_timeout"
    elapsed = time.perf_counter() - started
    assert elapsed < 3
    pid = int(pid_path.read_text())
    proc_status = Path("/proc") / str(pid) / "status"
    if proc_status.exists():
        assert "State:\tZ" in proc_status.read_text(), "grandchild is still running"
        try:
            os.waitpid(pid, os.WNOHANG)
        except ChildProcessError:
            pass
    record("deadline_kills_descendant", seconds=elapsed, descendant_running=False)
    command = ("from sailing_pdf._process import child_limits;child_limits(64,5);"
               "data=bytearray(256*1024*1024);print('unbounded')")
    code, output = run_bounded([sys.executable, "-c", command], b"", timeout=5, max_bytes=1000)
    assert code != 0 and b"unbounded" not in output
    record("per_process_address_space_limit", memory_mb=64, attempted_mb=256,
           exit_code=code, aggregate_tree_limit_proven=False)
    print(json.dumps(dict(selected_cases=len(evidence["cases"]), passed=True)), flush=True)


def compiled(source, work):
    """Build the other material packaging path once; dependencies remain separate."""
    project = work / "project-compiled"
    if project.exists():
        raise RuntimeError("compiled_project_already_exists")
    shutil.copytree(work / "project", project,
                    ignore=shutil.ignore_patterns("build", "*.egg-info", "__pycache__"))
    run(["apt-get", "update"], timeout=90)
    run(["apt-get", "install", "--no-install-recommends", "-y", "gcc", "libc6-dev"], timeout=120)
    assert shutil.which("gcc")
    run([sys.executable, "-m", "pip", "wheel", "--no-deps", "--no-cache-dir",
         "--wheel-dir", str(work / "wheels-compiled"), str(project)], timeout=120)
    wheels = list((work / "wheels-compiled").glob("sailing_pdf-*.whl"))
    assert len(wheels) == 1
    run([sys.executable, "-m", "pip", "install", "--no-index", "--no-deps",
         "--target", str(work / "site-compiled"), str(wheels[0])])
    (work / "compiled-build.json").write_text(json.dumps(dict(
        wheel=wheels[0].name, wheel_sha256=digest(wheels[0]),
        setup_sha256=digest(project / "setup.py"), native_source_sha256=digest(project / "sailing_pdf/_native.c"),
        compiler=subprocess.check_output(["gcc", "--version"], text=True).splitlines()[0],
    ), indent=2) + "\n", encoding="utf-8")


def native(source, work):
    """No new OCR; compare a C-core Korean page and table with frozen actual data."""
    sys.path[:0] = [str(work / "site-compiled"), str(work / "site")]
    import sailing_pdf
    from sailing_pdf import _native

    assert Path(sailing_pdf.__file__).is_relative_to(work / "site-compiled")
    assert sailing_pdf.engine_info()["native_core"] is True
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    reference = json.loads((source / "docs/web-real-korean-connectors-after.json").read_text(encoding="utf-8"))
    origin = json.loads((source / "docs/web-real-korean-list-before.json").read_text(encoding="utf-8"))["source"]
    with sailing_pdf.open(source / ".venv/web-real-corpus" / origin["filename"],
                          settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document[112]
        text = page.extract().text
        assert text == reference["text"]
        assert len(page.get_text("words")) == 151
    table_reference = json.loads((source / "docs/web-real-worker-result-reference.json").read_text(encoding="utf-8"))["result"]["pages"][0]
    with sailing_pdf.open(source / ".venv/web-real-corpus/tempo-paired.pdf",
                          settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document[22].extract().to_dict()
        # The reference normalized page number 23->1; every other field must match.
        page["number"] = 1
        assert json.loads(json.dumps(page)) == table_reference
    evidence = dict(method="Two different actual native paths after successful Linux C compilation: Korean prose and full table result. No OCR; same original frozen references.",
                    engine_info=sailing_pdf.engine_info(), native_module=str(_native.__file__),
                    native_binary_sha256=digest(_native.__file__), native_source_sha256=digest(source / "sailing_pdf/_native.c"),
                    korean_page=113, korean_words=151, korean_text_sha256=hashlib.sha256(text.encode()).hexdigest(),
                    table_page=23, table_result_fields_match=True, actual_pdf_page_extractions=2,
                    actual_ocr_calls=0, cpu_affinity_count=1)
    (work / "native.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(dict(native_core=True, actual_selected_pages=2, passed=True)), flush=True)


def sdist(source, work):
    project = work / "project-sdist"
    if project.exists():
        raise RuntimeError("sdist_project_already_exists")
    project.mkdir()
    for name in ("setup.py", "pyproject.toml", "MANIFEST.in", "README.md", "README.en.md",
                 "README.zh-CN.md", "README.ja.md", "CHANGELOG.md", "LICENSE", "NOTICE", "THIRD_PARTY_NOTICES.md"):
        shutil.copyfile(source / name, project / name)
    for name in ("sailing_pdf", "tests", "tools", "benchmarks"):
        shutil.copytree(source / name, project / name,
                        ignore=shutil.ignore_patterns("__pycache__", "*.dll", "*.pyd", "*.so", "*.dylib"))
    (project / "docs").mkdir()
    shutil.copyfile(source / "docs/real-document-cases.json", project / "docs/real-document-cases.json")
    run([sys.executable, "-m", "pip", "install", "--no-cache-dir", "--target", str(work / "buildtools"),
         "setuptools==84.2.1", "wheel"])
    env = dict(os.environ, PYTHONPATH=str(work / "buildtools"),
               PYTHONDONTWRITEBYTECODE="1")
    command = ("import os;os.chdir(" + repr(str(project)) + ");"
               "from setuptools.build_meta import build_sdist;"
               "print(build_sdist(" + repr(str(work / "sdist")) + "))")
    run([sys.executable, "-c", command], env=env)
    sdist_wheel(source, work)


def sdist_wheel(source, work):
    """Resume only the archive-to-wheel step after a preparation failure."""
    project = work / "project-sdist"
    env = dict(os.environ, PYTHONPATH=str(work / "buildtools"),
               PYTHONDONTWRITEBYTECODE="1")
    archives = list((work / "sdist").glob("*.tar.gz"))
    assert len(archives) == 1
    assert digest(project / "setup.py") == digest(source / "setup.py")
    run([sys.executable, "-m", "pip", "wheel", "--no-cache-dir", "--no-index", "--no-deps", "--no-build-isolation",
         "--wheel-dir", str(work / "wheels-sdist"), str(archives[0])], env=env)
    (work / "sdist-build.json").write_text(json.dumps(dict(
        archive=archives[0].name, archive_sha256=digest(archives[0]),
        setup_sha256=digest(project / "setup.py"), manifest_sha256=digest(project / "MANIFEST.in"),
        wheel_from_sdist=[dict(name=p.name, sha256=digest(p)) for p in (work / "wheels-sdist").glob("*.whl")],
    ), indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("prepare", "probe", "contracts", "compiled", "native", "sdist", "sdist-wheel"))
    parser.add_argument("--source", type=Path, default=Path("/src"))
    parser.add_argument("--work", type=Path, default=Path("/work"))
    args = parser.parse_args()
    {"prepare": prepare, "probe": probe, "contracts": contracts,
     "compiled": compiled, "native": native, "sdist": sdist,
     "sdist-wheel": sdist_wheel}[args.mode](args.source, args.work)
