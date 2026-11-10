# SPDX-License-Identifier: Apache-2.0
"""One real native page: cold/warm work counts and releasable traced cache memory."""

from __future__ import annotations

import argparse
import gc
import hashlib
import json
from pathlib import Path
import sys
import time
import tracemalloc
import weakref

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def evaluate():
    import psutil
    import sailing_pdf
    from sailing_pdf import extraction, paper_columnfix as core, _ocr, _process

    _process.child_limits(512, 15)
    process = psutil.Process()
    process.cpu_affinity([process.cpu_affinity()[0]])
    reference = json.loads((ROOT / "docs/web-real-korean-connectors-after.json").read_text(encoding="utf-8"))
    source = json.loads((ROOT / "docs/web-real-korean-list-before.json").read_text(encoding="utf-8"))["source"]
    path = ROOT / ".venv/web-real-corpus" / source["filename"]
    assert digest(path) == reference["source_sha256"]
    counts = dict(page_loads=0, glyph_analyses=0, text_page_loads=0, text_page_closes=0)
    chars = extraction._characters
    load_text, close_text = core.pdfium_raw.FPDFText_LoadPage, core.pdfium_raw.FPDFText_ClosePage

    def characters(*args, **kwargs):
        counts["glyph_analyses"] += 1
        return chars(*args, **kwargs)

    def text_loaded(*args):
        counts["text_page_loads"] += 1
        return load_text(*args)

    def text_closed(*args):
        counts["text_page_closes"] += 1
        return close_text(*args)

    def forbidden(*_args, **_kwargs):
        raise AssertionError("native cache cost probe started OCR")

    extraction._characters = characters
    core.pdfium_raw.FPDFText_LoadPage = text_loaded
    core.pdfium_raw.FPDFText_ClosePage = text_closed
    _ocr.run_bounded = forbidden
    _process.run_bounded = forbidden
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        load = document._load

        def page_loaded(*args, **kwargs):
            counts["page_loads"] += 1
            return load(*args, **kwargs)

        document._load = page_loaded
        gc.collect()
        tracemalloc.start()
        baseline, _ = tracemalloc.get_traced_memory()
        page = document[112]
        started = time.perf_counter()
        result = page.extract()
        words = page.get_text("words")
        tables = page.find_tables()
        cold_seconds = time.perf_counter() - started
        assert result.text == reference["text"] and result.markdown == reference["markdown"]
        assert [list(word) for word in words] == reference["words"]
        cold_counts = dict(counts)
        started = time.perf_counter()
        assert page.extract() is result
        assert page.get_text("words") == words
        assert page.find_tables() == tables
        warm_seconds = time.perf_counter() - started
        assert counts == cold_counts
        assert counts == dict(page_loads=1, glyph_analyses=1, text_page_loads=1, text_page_closes=1)
        del result, words, tables
        gc.collect()
        retained, peak = tracemalloc.get_traced_memory()
        memo_entries = len(page._memo)
        reference_page = weakref.ref(page)
        del page
        gc.collect()
        released, _ = tracemalloc.get_traced_memory()
        assert reference_page() is None and retained > released
        tracemalloc.stop()
    return dict(method=__doc__, source=path.name, source_sha256=digest(path), page=113,
                mode="off", dpi=96, cpu_affinity_count=1, memory_limit_mb=512,
                platform=sys.platform, python=sys.version, engine=sailing_pdf.engine_info(),
                cold_iterations=1, warm_iterations=1, cold_seconds=cold_seconds,
                warm_seconds=warm_seconds, cold_work_counts=cold_counts,
                warm_additional_work_counts={k: counts[k]-cold_counts[k] for k in counts},
                tracemalloc_baseline_bytes=baseline, traced_live_with_page_bytes=retained,
                traced_live_after_dropping_page_bytes=released,
                traced_released_with_page_cache_bytes=retained-released,
                traced_peak_since_start_bytes=peak, page_memo_entries=memo_entries,
                actual_ocr_calls=0, other_live_page_references=0,
                limitations=["Single native page on one host, not a latency distribution",
                             "tracemalloc instrumentation included in both timings",
                             "Document open, import and input hashing excluded from measured extraction",
                             "Releasable traced allocation difference includes Page and its cache; not total RSS/native-library memory",
                             "No general OCR performance, global speedup or memory-reduction percentage claim"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.child:
        print(json.dumps(evaluate(), ensure_ascii=True))
        return
    from sailing_pdf._process import run_bounded

    print(json.dumps(dict(source="KDI", page=113, cold=1, warm=1, ocr=0,
                          cpu_affinity=1, memory_mb=512, timeout=15, expected_seconds=2)), flush=True)
    code, output = run_bounded(
        [sys.executable, str(Path(__file__).resolve()), "--child", "--output", str(args.output)],
        b"", timeout=15, max_bytes=100_000, memory_mb=512,
    )
    assert code == 0, f"cache_cost_probe_failed:{code}"
    evidence = json.loads(output)
    evidence["runtime_source_sha256"] = {
        str(p.relative_to(ROOT)).replace("\\", "/"): digest(p)
        for p in (ROOT / "sailing_pdf").glob("*") if p.suffix in (".py", ".c", ".pyd")
    }
    evidence["probe_source_sha256"] = digest(Path(__file__))
    args.output.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: evidence[k] for k in ("cold_seconds", "warm_seconds", "cold_work_counts",
                      "warm_additional_work_counts", "traced_released_with_page_cache_bytes")}), flush=True)


if __name__ == "__main__":
    main()
