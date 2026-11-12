# SPDX-License-Identifier: Apache-2.0
"""Publication/rollback with frozen actual text/table data and actual PNG bytes."""

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import shutil
from types import SimpleNamespace

import pytest
import sailing_pdf
from sailing_pdf import _isolated, extraction
from cache_files import cached

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def staging_bundle(tmp_path):
    reference = ROOT / "docs/web-real-worker-result-reference.json"
    assert hashlib.sha256(reference.read_bytes()).hexdigest() == (
        "418a2286c178614c74cddb1bde76c3e3c5c109c6424aa50a9f7b679c29f7bdab"
    )
    data = deepcopy(json.loads(reference.read_text(encoding="utf-8"))["result"])
    # This PNG is a file-transport payload, not a page-render accuracy reference.
    source = ROOT / "docs/assets/tempo-poster-pdf-original.png"
    assert hashlib.sha256(source.read_bytes()).hexdigest() == (
        "0f1ca706a12d551a1b21a2af991f5d8b4d7ced7e69f06f7b3e21ce6d1589070b"
    )
    data["pages"][0]["image_path"] = "page-0001.png"
    result = _isolated._decode_result(data, sailing_pdf.Settings())
    staging = tmp_path / "staging"
    staging.mkdir()
    shutil.copyfile(source, staging / "page-0001.png")
    return result, staging, source


def test_publication_keeps_real_asset_and_unicode_json_markdown(tmp_path, staging_bundle):
    result, staging, original = staging_bundle
    output = tmp_path / "output"
    _isolated._publish(result, staging, output, sailing_pdf.Settings(), True)
    assert (output / "page-0001.png").read_bytes() == original.read_bytes()
    assert json.loads((output / "document.json").read_text(encoding="utf-8")) == json.loads(result.to_json())
    assert (output / "document.md").read_bytes() == (result.markdown + "\n").encode()
    assert sorted(p.name for p in output.iterdir()) == ["document.json", "document.md", "page-0001.png"]


@pytest.mark.parametrize("failure", ["copy_cancelled", "copy_deadline", "json_limit"])
def test_partial_publication_rolls_back_only_call_owned_files(monkeypatch, tmp_path, staging_bundle, failure):
    result, staging, original = staging_bundle
    output = tmp_path / "new-parent" / "output"
    clock = {"now": 0.0}
    monkeypatch.setattr(_isolated, "time", SimpleNamespace(monotonic=lambda: clock["now"]))
    settings = sailing_pdf.Settings(max_json_bytes=32) if failure == "json_limit" else sailing_pdf.Settings()
    if failure == "copy_cancelled":

        def cancelled(source, stream, deadline):
            with source.open("rb") as incoming:
                stream.write(incoming.read(32))
            raise KeyboardInterrupt("injected during actual asset copy")

        monkeypatch.setattr(_isolated, "_copy_asset", cancelled)
        error, message = KeyboardInterrupt, "injected"
    elif failure == "copy_deadline":
        copy = _isolated._copy_asset

        def expired(source, stream, deadline):
            copy(source, stream, deadline)
            clock["now"] = 11.0

        monkeypatch.setattr(_isolated, "_copy_asset", expired)
        error, message = TimeoutError, "^isolation_timeout$"
    else:
        error, message = ValueError, "^output_limit_exceeded$"
    with pytest.raises(error, match=message):
        _isolated._publish(result, staging, output, settings, True, deadline=10)
    assert not output.exists() and not output.parent.exists()
    assert (staging / "page-0001.png").read_bytes() == original.read_bytes()


def test_mid_publication_collision_does_not_remove_other_writer_file(monkeypatch, tmp_path, staging_bundle):
    result, staging, _original = staging_bundle
    output = tmp_path / "output"
    init = extraction._Assets.__init__

    def concurrent_writer(assets, directory, settings, **kwargs):
        init(assets, directory, settings, **kwargs)
        (directory / "page-0001.png").write_bytes(b"other writer")

    monkeypatch.setattr(extraction._Assets, "__init__", concurrent_writer)
    with pytest.raises(FileExistsError):
        _isolated._publish(result, staging, output, sailing_pdf.Settings(), True)
    assert (output / "page-0001.png").read_bytes() == b"other writer"
    assert sorted(p.name for p in output.iterdir()) == ["page-0001.png"]


def test_asset_path_escape_is_rejected_before_creating_output(tmp_path, staging_bundle):
    result, staging, _original = staging_bundle
    from dataclasses import replace

    result = replace(result, pages=(replace(result.pages[0], image_path="../outside.png"),))
    output = tmp_path / "output"
    with pytest.raises(ValueError, match="^worker_result_invalid$"):
        _isolated._publish(result, staging, output, sailing_pdf.Settings(), True)
    assert not output.exists()


def test_actual_isolated_export_never_opens_pdf_in_parent_and_cleans_staging(monkeypatch, tmp_path):
    import math
    from PIL import Image
    from contextlib import closing

    source = cached("web-real-corpus/ircc-imm5257e.pdf")
    assert hashlib.sha256(source.read_bytes()).hexdigest() == (
        "0dc03b24e7914a178ad29e2cfae811045835a1d36d7a3c35f040251d0aca562e"
    )
    original = _isolated.tempfile.TemporaryDirectory
    temporary_paths = []

    def temporary(*args, **kwargs):
        directory = original(*args, **dict(kwargs, dir=tmp_path))
        temporary_paths.append(Path(directory.name))
        return directory

    def forbidden(*_args, **_kwargs):
        raise AssertionError("parent tried to parse PDF")

    monkeypatch.setattr(_isolated.tempfile, "TemporaryDirectory", temporary)
    monkeypatch.setattr(sailing_pdf.document, "open_pdf", forbidden)
    output = tmp_path / "result"
    result = sailing_pdf.extract_isolated(
        source, output, dpi=72, extract_images=False,
        settings=sailing_pdf.Settings(ocr="off", isolation_timeout=10),
    )
    assert len(result.pages) == 1
    page = result.pages[0]
    assert page.diagnostics.kind == "unsupported_xfa"
    assert hashlib.sha256(result.text.encode()).hexdigest() == (
        "a68b6b158382ab3127da4b0e9d7da04bc4e72d184f6494bb6a75f21884b19ec8"
    )
    assert json.loads((output / "document.json").read_text(encoding="utf-8")) == json.loads(result.to_json())
    assert (output / "document.md").read_bytes() == (result.markdown + "\n").encode()
    with closing(Image.open(output / page.image_path)) as image:
        assert image.size == (math.ceil(page.width), math.ceil(page.height))
    assert temporary_paths and all(not path.exists() for path in temporary_paths)
