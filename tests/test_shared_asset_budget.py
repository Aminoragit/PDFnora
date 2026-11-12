# SPDX-License-Identifier: Apache-2.0
"""Cross-worker export reservations on an actual published nested Form image."""

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import threading
import sys
import time

from PIL import Image
import pytest
import sailing_pdf
from sailing_pdf import extraction
from sailing_pdf import _process
from sailing_pdf._asset_budget import SharedAssetBudget
from cache_files import cached

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def poster(monkeypatch):
    source = json.loads((ROOT / "docs/web-real-nested-image-reference.json").read_text(encoding="utf-8"))
    expected = source["images"][0]
    reference = dict(size=expected["pixels"], rgb_pixels_sha256=expected["source_rgb_sha256"])
    path = cached("web-real-corpus/dinov2-v2.pdf")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == source["input_sha256"]
    with sailing_pdf.open(path, settings=sailing_pdf.Settings(ocr="off")) as document:
        page = document._load(3)
        try:
            selected = [pair for index, pair in enumerate(extraction.page_objects(
                page, (extraction.raw.FPDF_PAGEOBJ_IMAGE,))) if index == 0]
            assert len(selected) == 1
            assert list(selected[0][0].get_px_size()) == reference["size"]
            assert extraction._original_size_matrix(selected[0][0], *reference["size"]) is not None
            # Select one independently decoded source Form image; unrelated
            # objects are not part of this one-image reservation contract.
            monkeypatch.setattr(extraction, "page_objects", lambda *_args: iter(selected))
            yield page, reference
        finally:
            page.close()


def _assets(tmp_path, settings, *, max_pixels, max_images):
    path = tmp_path / "budget.sqlite"
    SharedAssetBudget.create(path, pixels=max_pixels, images=max_images)
    assets = []
    for name in ("first", "second"):
        directory = tmp_path / name
        directory.mkdir()
        assets.append(extraction._Assets(directory, settings, shared=True, budget=SharedAssetBudget(path)))
    return assets


@pytest.mark.parametrize("kind", ["pixels", "images"])
def test_second_export_reserves_shared_budget_before_decode(poster, tmp_path, monkeypatch, kind):
    page, reference = poster
    pixels = reference["size"][0] * reference["size"][1]
    settings = sailing_pdf.Settings(ocr="off", max_total_pixels=pixels*2, max_images=2)
    assets = _assets(tmp_path, settings, max_pixels=pixels if kind == "pixels" else pixels*2,
                     max_images=1 if kind == "images" else 2)
    decode, calls = extraction._image_bitmap, []

    def counted(*args):
        calls.append(True)
        return decode(*args)

    monkeypatch.setattr(extraction, "_image_bitmap", counted)
    try:
        warnings = []
        blocks = extraction._image_blocks(page, 4, 96, (816, 1056), assets[0], warnings)
        assert len(blocks) == 1 and not warnings
        error = "total_pixel_limit_exceeded" if kind == "pixels" else "image_limit_exceeded"
        with pytest.raises(ValueError, match="^" + error + "$"):
            extraction._image_blocks(page, 4, 96, (816, 1056), assets[1], [])
        assert len(calls) == 1 and assets[1].pixels == 0
        for asset in assets:
            asset.finish()
        assert not list(assets[1].directory.iterdir())
        with Image.open(assets[0].directory / blocks[0].image_path) as image:
            assert list(image.size) == reference["size"]
            with image.convert("RGB") as rgb:
                assert hashlib.sha256(rgb.tobytes()).hexdigest() == reference["rgb_pixels_sha256"]
    finally:
        for asset in assets:
            asset.finish(raise_errors=False)


def test_concurrent_connections_never_oversubscribe_single_real_image_budget(tmp_path):
    reference = json.loads((ROOT / "docs/web-real-poster-image-evidence.json").read_text(encoding="utf-8"))["images"][0]
    pixels = reference["size"][0] * reference["size"][1]
    path = tmp_path / "budget.sqlite"
    SharedAssetBudget.create(path, pixels=pixels, images=1)
    barrier = threading.Barrier(2)

    def reserve():
        budget = SharedAssetBudget(path)
        try:
            barrier.wait(timeout=3)
            try:
                budget.reserve("pixels", pixels)
                return "reserved"
            except ValueError as error:
                return str(error)
        finally:
            budget.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(reserve) for _ in range(2)]
        results = [f.result(timeout=3) for f in futures]
    assert sorted(results) == ["reserved", "total_pixel_limit_exceeded"]
    budget = SharedAssetBudget(path)
    try:
        assert budget.snapshot()["used"]["pixels"] == pixels
    finally:
        budget.close()


def test_failed_decode_releases_reserved_pixels_for_other_worker(poster, tmp_path, monkeypatch):
    page, reference = poster
    pixels = reference["size"][0] * reference["size"][1]
    settings = sailing_pdf.Settings(ocr="off", max_total_pixels=pixels, max_images=2)
    assets = _assets(tmp_path, settings, max_pixels=pixels, max_images=2)
    decode = extraction._image_bitmap

    def failed(*_args):
        raise extraction.PdfiumError("injected actual-image decode failure")

    monkeypatch.setattr(extraction, "_image_bitmap", failed)
    try:
        warnings = []
        assert extraction._image_blocks(page, 4, 96, (816, 1056), assets[0], warnings) == []
        assert warnings == ["image_extraction_failed"]
        assert assets[0].pixels == 0
        monkeypatch.setattr(extraction, "_image_bitmap", decode)
        blocks = extraction._image_blocks(page, 4, 96, (816, 1056), assets[1], [])
        assert len(blocks) == 1 and assets[1].pixels == pixels
        assert assets[1]._budget.snapshot()["used"] == dict(pixels=pixels, images=2)
    finally:
        for asset in assets:
            asset.finish(raise_errors=False)


def test_busy_deadline_then_killed_transaction_releases_file_lock(tmp_path):
    path = tmp_path / "budget.sqlite"
    marker = tmp_path / "locked"
    SharedAssetBudget.create(path, pixels=100, images=1)
    script = (
        "import pathlib,sqlite3,sys,time;connection=sqlite3.connect(sys.argv[1]);"
        "connection.execute('BEGIN IMMEDIATE');"
        "connection.execute('UPDATE quota SET state=state WHERE id=1');"
        "pathlib.Path(sys.argv[2]).touch();time.sleep(5)"
    )
    command = [sys.executable, "-c", script, str(path), str(marker)]
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(_process.run_bounded, command, b"", timeout=.8, max_bytes=100)
        deadline = time.monotonic() + .6
        while not marker.is_file() and time.monotonic() < deadline:
            time.sleep(.005)
        assert marker.is_file()
        budget = SharedAssetBudget(path, deadline=time.monotonic()+.1)
        try:
            with pytest.raises(TimeoutError, match="^worker_timeout$"):
                budget.reserve("pixels", 100)
        finally:
            budget.close()
        with pytest.raises(TimeoutError, match="^process_timeout$"):
            future.result(timeout=2)
    budget = SharedAssetBudget(path)
    try:
        budget.reserve("pixels", 100)
        assert budget.snapshot()["used"] == dict(pixels=100, images=0)
    finally:
        budget.close()


def test_actual_worker_render_uses_budget_and_removes_private_state(tmp_path, monkeypatch):
    path = cached("web-real-corpus/ircc-imm5257e.pdf")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == (
        "0dc03b24e7914a178ad29e2cfae811045835a1d36d7a3c35f040251d0aca562e"
    )
    settings = sailing_pdf.Settings(ocr="off", worker_timeout=5)
    output = tmp_path / "output"
    output.mkdir()
    paths = []
    create = SharedAssetBudget.create

    def tracked(path, **kwargs):
        paths.append(path)
        return create(path, **kwargs)

    monkeypatch.setattr(SharedAssetBudget, "create", tracked)
    with sailing_pdf.open(path, settings=settings) as document:
        expected = document[0].extract()
        assets = extraction._Assets(output, settings)
        try:
            pages = extraction._run_workers(document, 2, 96, assets, True, False, True)
            assert len(pages) == 1 and pages[0].text == expected.text
            assert pages[0].diagnostics == expected.diagnostics
            assert assets.pixels == pages[0].width_px * pages[0].height_px
            assert paths and not paths[0].exists() and not paths[0].parent.exists()
            assert [p.name for p in output.iterdir()] == ["page-0001.png"]
            with Image.open(output / "page-0001.png") as image:
                assert image.size == (pages[0].width_px, pages[0].height_px)
        finally:
            assets.finish(raise_errors=False)


def test_two_real_workers_share_image_limit_and_rollback_output(tmp_path, monkeypatch):
    path = cached("web-real-corpus/tempo-paired.pdf")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == (
        "628567964c4cec8c36fc1fe2a9d10de6321b9a7dbaffd9563bdea7a03caccee7"
    )
    group = extraction._run_worker_group
    snapshots, paths = [], []

    def checked(*args, **kwargs):
        budget_path = kwargs["budget_path"]
        paths.append(budget_path)
        try:
            return group(*args, **kwargs)
        finally:
            budget = SharedAssetBudget(budget_path)
            try:
                snapshots.append(budget.snapshot())
            finally:
                budget.close()

    monkeypatch.setattr(extraction, "_run_worker_group", checked)
    output = tmp_path / "new" / "output"
    with pytest.raises(ValueError, match="^image_limit_exceeded$"):
        sailing_pdf.extract(path, output, workers=2, dpi=72, render_pages=False, tables=False,
                            settings=sailing_pdf.Settings(ocr="off", max_images=1, worker_timeout=5))
    assert len(snapshots) == 1 and snapshots[0]["used"]["images"] == 1
    assert snapshots[0]["used"]["pixels"] <= snapshots[0]["limits"]["pixels"]
    assert not output.exists() and not output.parent.exists()
    assert not paths[0].exists() and not paths[0].parent.exists()
