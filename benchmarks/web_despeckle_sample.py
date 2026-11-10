# SPDX-License-Identifier: Apache-2.0
"""One real scan, bounded to one CPU and 512 MiB; no recognition model."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def evaluate(force_probe=False):
    from contextlib import closing
    import time
    import weakref

    from sailing_pdf._process import child_limits

    child_limits(512, 15)
    import psutil
    from PIL import Image, ImageChops
    import sailing_pdf
    from sailing_pdf import _ocr_geometry as geometry

    process = psutil.Process()
    process.cpu_affinity([process.cpu_affinity()[0]])
    path = ROOT / ".venv/web-real-corpus/nist-handbook.pdf"
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    assert digest == "2274bff0b4707f762948f5277eeb2bc2c008f60d66421dd38209bdd1e72fbf41"
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document._load(40)
        try:
            bitmap = page.render(scale=2, grayscale=True)
            try:
                with closing(bitmap.to_pil()) as view:
                    image = view.copy()
            finally:
                bitmap.close()
        finally:
            page.close()
    references, checkpoints, originals = [], [], []

    def track(owner, name):
        original = getattr(owner, name)
        originals.append((owner, name, original))

        def captured(*args, **kwargs):
            result = original(*args, **kwargs)
            references.append(weakref.ref(result))
            if force_probe and owner is ImageChops and name == "multiply":
                histogram = Image.Image.histogram
                reference = weakref.ref(result)

                def admitted_histogram(*args, **kwargs):
                    values = histogram(reference(), *args, **kwargs)
                    values[255] = max(values[255], 1024)
                    return values

                result.histogram = admitted_histogram
            return result

        setattr(owner, name, captured)

    for name in ("crop", "filter", "point"):
        track(Image.Image, name)
    track(ImageChops, "multiply")
    track(Image, "new")

    def allocation(*args, **kwargs):
        opened = []
        for reference in references:
            buffer = reference()
            if buffer is not None:
                try:
                    buffer.getpixel((0, 0))
                except ValueError:
                    continue
                opened.append(list(buffer.size))
        checkpoints.append({"open_owned_sizes": opened})
        return bytearray(*args, **kwargs)

    geometry.bytearray = allocation
    source = image.tobytes()
    started = time.perf_counter()
    cleaned = None
    try:
        cleaned = geometry.despeckle(image)
        seconds = time.perf_counter() - started
        assert image.tobytes() == source
        return dict(
            source="nist-handbook",
            page=41,
            input_sha256=digest,
            dpi=144,
            noise_probe_control="force_admission" if force_probe else "natural",
            size=list(image.size),
            cpu_affinity_count=len(process.cpu_affinity()),
            seconds=seconds,
            cleaned=cleaned is not None,
            input_pixels_sha256=hashlib.sha256(source).hexdigest(),
            output_pixels_sha256=hashlib.sha256(cleaned.tobytes()).hexdigest() if cleaned else None,
            allocation_checkpoints=checkpoints,
            runtime_sha256=hashlib.sha256(
                (ROOT / "sailing_pdf/_ocr_geometry.py").read_bytes()
            ).hexdigest(),
            actual_ocr_processes=0,
        )
    finally:
        del geometry.bytearray
        for owner, name, original in reversed(originals):
            setattr(owner, name, original)
        if cleaned is not None:
            cleaned.close()
        image.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--child", action="store_true")
    parser.add_argument("--stage", choices=("before", "after"), default="after")
    parser.add_argument("--force-probe", action="store_true")
    args = parser.parse_args()
    if args.child:
        print(json.dumps(evaluate(args.force_probe)), flush=True)
    else:
        from sailing_pdf._process import run_bounded

        status, output = run_bounded(
            [
                sys.executable,
                str(Path(__file__).resolve()),
                "--child",
                *(["--force-probe"] if args.force_probe else []),
            ],
            b"",
            timeout=20,
            max_bytes=16000,
            memory_mb=512,
            env=dict(
                os.environ, OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", MKL_NUM_THREADS="1"
            ),
        )
        assert status == 0, (status, output)
        result = json.loads(output)
        prefix = "forced-" if args.force_probe else ""
        if args.stage == "after":
            before = json.loads(
                (ROOT / f"docs/web-real-despeckle-{prefix}before.json").read_text(encoding="utf-8")
            )
            for key in (
                "input_sha256",
                "size",
                "input_pixels_sha256",
                "output_pixels_sha256",
                "cleaned",
            ):
                assert result[key] == before[key], key
            if args.force_probe:
                assert result["allocation_checkpoints"]
            assert all(not item["open_owned_sizes"] for item in result["allocation_checkpoints"])
        (ROOT / f"docs/web-real-despeckle-{prefix}{args.stage}.json").write_text(
            json.dumps(result, indent=2) + "\n", encoding="utf-8"
        )
        print(json.dumps(result))
