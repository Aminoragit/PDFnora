# SPDX-License-Identifier: Apache-2.0
"""One bounded real Form image with an independent affine reference."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def evaluate():
    from sailing_pdf._process import child_limits

    child_limits(512, 15)
    import psutil

    process = psutil.Process()
    process.cpu_affinity([process.cpu_affinity()[0]])
    import cv2
    import numpy as np
    from PIL import Image
    from pypdf import PdfReader
    import tempfile
    import time
    import sailing_pdf
    from sailing_pdf import extraction, paper_columnfix as core

    cv2.setNumThreads(1)
    path = ROOT / ".venv/web-real-corpus/dinov2-v2.pdf"
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    assert digest == "3add205547f3ece5fb1ac7a91720aa9fabf02d9cde29a096643ff022449f3e91"
    source = PdfReader(path).pages[3]["/Resources"]["/XObject"]["/Im3"]["/Resources"]["/XObject"][
        "/Im0"
    ]
    width, height = source["/Width"], source["/Height"]
    rgb = np.frombuffer(source.get_data(), dtype=np.uint8).reshape(height, width, 3)
    rgba = np.concatenate([rgb, np.full((height, width, 1), 255, dtype=np.uint8)], axis=2)
    forward = np.array([[1.0, 0.0], [-0.25, 1.0]])
    forward /= np.linalg.svd(forward, compute_uv=False).min()
    corners = np.array([[0, 0], [width, 0], [0, height], [width, height]]) @ forward.T
    low = corners.min(axis=0)
    size = tuple(np.ceil(corners.max(axis=0) - low - 1e-7).astype(int))
    mapping = np.column_stack([forward, forward @ np.array([0.5, 0.5]) - low - 0.5])
    expected = cv2.warpAffine(
        rgba,
        mapping,
        size,
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(0, 0, 0, 0),
    )
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document._load(3)
        obj, _ = next(core.page_objects(page, (core.pdfium_raw.FPDF_PAGEOBJ_IMAGE,)))
        form = obj.container
        matrix = form.get_matrix()
        a, b, c, d, e, f = matrix.get()
        form.set_matrix(type(matrix)(a, 0.25, c, d, e, f))
        output = Path(tempfile.mkdtemp(prefix="affine-image-", dir=ROOT / ".venv/web-real-qa"))
        assets = extraction._Assets(output, document.settings)
        try:
            obj, parent = next(core.page_objects(page, (core.pdfium_raw.FPDF_PAGEOBJ_IMAGE,)))
            objects = extraction.page_objects
            extraction.page_objects = lambda *_: iter([(obj, parent)])
            started = time.perf_counter()
            warnings = []
            try:
                blocks = extraction._image_blocks(page, 4, 96, (816, 1056), assets, warnings)
                queued = assets._pending_bytes
                assets.finish()
            finally:
                extraction.page_objects = objects
            seconds = time.perf_counter() - started
            assert len(blocks) == 1 and not warnings
            target = output / blocks[0].image_path
            with Image.open(target) as image:
                actual = np.asarray(image.convert("RGBA"))
                assert image.size == size
            interior = (actual[:, :, 3] == 255) & (expected[:, :, 3] == 255)
            delta = np.abs(actual.astype(float) - expected.astype(float))
            color = float(delta[interior, :3].mean())
            alpha = float(delta[:, :, 3].mean())
            assert color < 4 and alpha < 1.5
            return dict(
                source="dinov2-v2",
                page=4,
                input_sha256=digest,
                condition="live parent shear .25; original file unchanged",
                source_size=[width, height],
                output_size=[int(v) for v in size],
                source_pixels=width * height,
                accounted_pixels=assets.pixels,
                queued_byte_weight=queued,
                rgb_interior_mae=color,
                alpha_mae=alpha,
                output=str(target),
                seconds=seconds,
                warnings=warnings,
                cpu_affinity_count=len(process.cpu_affinity()),
                opencv_threads=cv2.getNumThreads(),
                memory_limit_mb=512,
                timeout_seconds=20,
                runtime_sha256={
                    str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in [
                        ROOT / "sailing_pdf/extraction.py",
                        ROOT / "sailing_pdf/_image_orientation.py",
                    ]
                },
            )
        finally:
            form.set_matrix(matrix)
            assets.finish(raise_errors=False)
            page.close()


if __name__ == "__main__":
    if "--child" in sys.argv:
        try:
            print(json.dumps(evaluate()), flush=True)
        except BaseException as error:
            print(
                json.dumps(dict(error=type(error).__name__, message=str(error)[:300])), flush=True
            )
            raise
    else:
        from sailing_pdf._process import run_bounded

        env = dict(os.environ, OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", MKL_NUM_THREADS="1")
        status, output = run_bounded(
            [sys.executable, str(Path(__file__).resolve()), "--child"],
            b"",
            timeout=20,
            max_bytes=16000,
            memory_mb=512,
            env=env,
        )
        assert status == 0, (status, output)
        result = json.loads(output)
        (ROOT / "docs/web-real-affine-after.json").write_text(
            json.dumps(result, indent=2) + "\n", encoding="utf-8"
        )
        print(json.dumps(result))
