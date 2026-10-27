# SPDX-License-Identifier: Apache-2.0
"""Whole-document process isolation: even PDF opening happens in the child."""
from __future__ import annotations

import json
import math
import os
import pickle
import re
import shutil
import sys
import tempfile
from pathlib import Path

from ._process import run_bounded
from .paper_columnfix import Box, Settings, read_source

_CODE = re.compile(r"[a-z][a-z0-9_]{0,79}")


def _decode_result(data, settings):
    """Rebuild known result types from JSON, never execute a worker's pickle."""
    from .extraction import Block, Diagnostics, DocumentResult, PageResult, PixelBox, TableCell

    def box(value):
        if value is None:
            return None
        result = Box(**value)
        if not all(type(v) in (int, float) and math.isfinite(v) for v in
                   (result.x0, result.y0, result.x1, result.y1)):
            raise ValueError("worker_result_invalid")
        return result

    def cell(value):
        return TableCell(**dict(value, bbox=box(value["bbox"])))

    pages, characters = [], 0
    if len(data["pages"]) > settings.max_pages:
        raise ValueError("page_limit_exceeded")
    for number, value in enumerate(data["pages"], 1):
        blocks = []
        if value["number"] != number:
            raise ValueError("worker_result_invalid")
        for block in value["blocks"]:
            if block["type"] not in ("text", "image", "table"):
                raise ValueError("worker_result_invalid")
            if not all(isinstance(block[key], str) for key in ("content", "markdown")):
                raise ValueError("worker_result_invalid")
            characters += len(block["content"]) + len(block["markdown"])
            if characters > settings.max_output_chars:
                raise ValueError("output_limit_exceeded")
            blocks.append(Block(**dict(block, bbox=PixelBox(**block["bbox"]),
                                       rect=box(block["rect"]),
                                       rows=tuple(tuple(row) for row in block["rows"])
                                       if block["rows"] is not None else None,
                                       cells=tuple(cell(c) for c in block["cells"])
                                       if block["cells"] is not None else None)))
        diagnostics = value["diagnostics"]
        pages.append(PageResult(**dict(value, blocks=tuple(blocks), diagnostics=Diagnostics(
            **dict(diagnostics, warnings=tuple(diagnostics["warnings"]))))))
    return DocumentResult(**dict(data, pages=tuple(pages)))


def _publish(result, staging, output_dir, settings, document_files):
    """Parent publishes only expected, regular assets, with exclusive creation."""
    from .extraction import _ASSET_NAME, _Assets, _json_pieces
    directory = Path(output_dir).absolute()
    if directory.is_symlink() or (directory.exists() and not directory.is_dir()):
        raise ValueError("invalid_output_directory")
    if directory.exists() and any(directory.iterdir()):
        raise ValueError("output_directory_not_empty")
    names = set()
    for page in result.pages:
        for name in (page.image_path, *(b.image_path for b in page.blocks)):
            if name is not None:
                if not isinstance(name, str) or not _ASSET_NAME.fullmatch(name):
                    raise ValueError("worker_result_invalid")
                names.add(name)
    sources = []
    for name in sorted(names):
        source = staging / name
        if source.is_symlink() or not source.is_file():
            raise ValueError("worker_result_invalid")
        sources.append(source)
    created_directories = []
    missing = directory
    while not missing.exists():
        created_directories.append(missing)
        missing = missing.parent
    assets = None
    try:
        directory.mkdir(parents=True, exist_ok=True)
        assets = _Assets(directory, settings)
        for source in sources:
            target = directory / source.name
            with target.open("xb") as stream:
                assets.created.append(target)
                with source.open("rb") as incoming:
                    shutil.copyfileobj(incoming, stream, length=65536)
        if document_files:
            assets.write_text("document.json", _json_pieces(result, 2, settings.max_json_bytes))
            assets.write("document.md", (result.markdown + "\n").encode("utf-8"))
    except BaseException:
        if assets is not None:
            for target in reversed(assets.created):
                target.unlink(missing_ok=True)
        for path in created_directories:
            try:
                path.rmdir()
            except OSError:
                break
        raise
    finally:
        if assets is not None:
            assets.finish(raise_errors=False)


def extract_isolated(source, output_dir=None, *, dpi=96, password="", settings=None,
                     render_pages=True, extract_images=True, workers=1, tables=True,
                     document_files=True):
    """Same result as extract, with a wall deadline and a process memory budget.

    PDF parsing/rendering and OCR stay in a disposable process tree. Windows uses
    an aggregate-memory Job Object; POSIX uses RLIMIT_AS per process and RLIMIT_CPU.
    This provides fault/resource containment, not filesystem or network sandboxing.
    """
    from .extraction import _json_pieces, pixel_size
    settings = settings or Settings()
    pixel_size((1.0, 1.0), dpi, settings)
    if type(workers) is not int or workers < 1:
        raise ValueError("invalid_workers")
    if not isinstance(password, str):
        raise ValueError("invalid_password")
    source = read_source(source, settings)
    if isinstance(source, Path):
        source = source.resolve()
    if output_dir is not None:
        directory = Path(output_dir).absolute()
        if directory.is_symlink() or (directory.exists() and not directory.is_dir()):
            raise ValueError("invalid_output_directory")
        if directory.exists() and any(directory.iterdir()):
            raise ValueError("output_directory_not_empty")
    launcher = ("import sys\nsys.path.insert(0, {!r})\n"
                "from sailing_pdf._process import child_limits\nchild_limits({}, {!r})\n"
                "from sailing_pdf._isolated import main\nmain()\n").format(
                    str(Path(__file__).resolve().parent.parent),
                    settings.isolation_memory_mb, settings.isolation_timeout)
    with tempfile.TemporaryDirectory(prefix="sailing-pdf-") as temporary:
        staging = Path(temporary)
        job = {"source": source, "output_dir": staging if output_dir is not None else None,
               "settings": settings, "dpi": dpi, "password": password,
               "render_pages": render_pages, "extract_images": extract_images,
               "workers": workers, "tables": tables, "document_files": False}
        try:
            code, payload = run_bounded([sys.executable, "-c", launcher], pickle.dumps(job),
                                        timeout=settings.isolation_timeout,
                                        max_bytes=settings.max_json_bytes + 1024,
                                        memory_mb=settings.isolation_memory_mb)
        except TimeoutError:
            raise TimeoutError("isolation_timeout") from None
        if code:
            raise RuntimeError("isolated_process_failed")
        try:
            message = json.loads(payload)
            status = message["status"]
        except (KeyError, TypeError, json.JSONDecodeError, RecursionError):
            raise RuntimeError("worker_result_invalid") from None
        if status == "error":
            kind, error = message.get("kind"), message.get("code")
            if not isinstance(error, str) or not _CODE.fullmatch(error) or not isinstance(kind, str):
                raise ValueError("worker_result_invalid")
            errors = {"ValueError": ValueError, "TypeError": TypeError,
                      "MemoryError": MemoryError, "FileNotFoundError": FileNotFoundError,
                      "TimeoutError": TimeoutError, "OSError": OSError}
            raise errors.get(kind, RuntimeError)(error)
        try:
            if message["status"] != "ok":
                raise ValueError("worker_result_invalid")
            result = _decode_result(message["result"], settings)
        except (KeyError, TypeError, json.JSONDecodeError, RecursionError):
            raise RuntimeError("worker_result_invalid") from None
        # Enforce the same JSON ceiling as an ordinary exported result.
        for _piece in _json_pieces(result, None, settings.max_json_bytes):
            pass
        if output_dir is not None:
            _publish(result, staging, output_dir, settings, document_files)
        return result


def main():
    from .extraction import extract
    if os.name != "nt":
        os.environ["_SAILING_PDF_GROUP"] = str(os.getpgrp())
    try:
        job = pickle.load(sys.stdin.buffer)  # trusted parent input, private stdin
        result = extract(**job)
        # Bounded serialization before writing to the parent.
        payload = '{"status":"ok","result":' + result.to_json(
            indent=None, max_bytes=job["settings"].max_json_bytes) + "}"
    except BaseException as error:
        code = str(error)
        if not _CODE.fullmatch(code):
            code = "pdf_extraction_failed"
        payload = json.dumps({"status": "error", "kind": type(error).__name__, "code": code})
    sys.stdout.buffer.write(payload.encode("utf-8"))
    sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
