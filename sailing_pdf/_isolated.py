# SPDX-License-Identifier: Apache-2.0
"""Whole-document process isolation: even PDF opening happens in the child."""
from __future__ import annotations

import json
import os
import pickle
import re
import sys
import tempfile
import time
from pathlib import Path

from ._process import run_bounded
from .paper_columnfix import Box, Settings, read_source

_CODE = re.compile(r"[a-z][a-z0-9_]{0,79}")


def _remaining(deadline):
    if deadline is None:
        return None
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("isolation_timeout")
    return remaining


def _checked_pieces(pieces, deadline):
    for piece in pieces:
        _remaining(deadline)
        yield piece
        _remaining(deadline)


def _markdown_pieces(result):
    first = True
    for page in result.pages:
        for block in page.blocks:
            if block.markdown:
                if not first:
                    yield "\n\n"
                yield block.markdown
                first = False
    yield "\n"


def _copy_asset(source, stream, deadline):
    with source.open("rb") as incoming:
        while True:
            _remaining(deadline)
            chunk = incoming.read(65536)
            _remaining(deadline)
            if not chunk:
                break
            stream.write(chunk)
            _remaining(deadline)


def _decode_result(data, settings, *, expected_dpi=None, expected_pages=None):
    """Rebuild known result types from JSON, never execute a worker's pickle."""
    from .extraction import Block, Diagnostics, DocumentResult, PageResult, PixelBox, TableCell
    from ._result_validation import validate_result

    validate_result(data, settings, expected_dpi=expected_dpi, expected_pages=expected_pages)

    def box(value):
        if value is None:
            return None
        return Box(**value)

    def cell(value):
        return TableCell(**dict(value, bbox=box(value["bbox"])))

    pages = []
    for number, value in enumerate(data["pages"], 1):
        blocks = []
        for block in value["blocks"]:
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


def _publish(result, staging, output_dir, settings, document_files, *, deadline=None):
    """Parent publishes only expected, regular assets, with exclusive creation."""
    from .extraction import _ASSET_NAME, _Assets, _json_pieces
    _remaining(deadline)
    directory = Path(output_dir).absolute()
    if directory.is_symlink() or (directory.exists() and not directory.is_dir()):
        raise ValueError("invalid_output_directory")
    if directory.exists() and any(directory.iterdir()):
        raise ValueError("output_directory_not_empty")
    names = set()
    for page in result.pages:
        _remaining(deadline)
        for name in (page.image_path, *(b.image_path for b in page.blocks)):
            if name is not None:
                if not isinstance(name, str) or not _ASSET_NAME.fullmatch(name):
                    raise ValueError("worker_result_invalid")
                names.add(name)
    sources = []
    for name in sorted(names):
        _remaining(deadline)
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
            _remaining(deadline)
            target = directory / source.name
            with target.open("xb") as stream:
                assets.created.append(target)
                _copy_asset(source, stream, deadline)
            _remaining(deadline)
        if document_files:
            assets.write_text("document.json", _checked_pieces(
                _json_pieces(result, 2, settings.max_json_bytes), deadline))
            assets.write_text("document.md", _checked_pieces(_markdown_pieces(result), deadline))
        _remaining(deadline)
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
    """Same result as extract, sharing one deadline and a process memory budget.

    PDF parsing/rendering and OCR stay in a disposable process tree. Windows uses
    an aggregate-memory Job Object; Linux uses RLIMIT_AS per process and RLIMIT_CPU;
    macOS cannot limit the address space and applies RLIMIT_CPU only.
    This provides fault/resource containment, not filesystem or network sandboxing.
    In-memory input is written once to a private temporary file the child reads.
    Parent input/serialization/publication check the same deadline between steps;
    a currently running caller stream/file operation is not forcibly interrupted.
    """
    from .extraction import _json_pieces, _spill, pixel_size
    settings = settings or Settings()
    deadline = time.monotonic() + settings.isolation_timeout
    pixel_size((1.0, 1.0), dpi, settings)
    if type(workers) is not int or workers < 1:
        raise ValueError("invalid_workers")
    if not isinstance(password, str):
        raise ValueError("invalid_password")
    source = read_source(source, settings, check=lambda: _remaining(deadline))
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
        _remaining(deadline)
        if not isinstance(source, Path):
            # The memory-limited child then reads a private file lazily instead of
            # unpickling a whole copy of the bytes.
            try:
                source = _spill(source, Path(temporary) / "input.pdf", lambda: _remaining(deadline))
            except TimeoutError:
                raise
            except OSError:
                pass  # A full temporary disk: send the bytes with the job.
        staging = Path(temporary) / "output"  # Created by the child's export.
        job = {"source": source, "output_dir": staging if output_dir is not None else None,
               "settings": settings, "dpi": dpi, "password": password,
               "render_pages": render_pages, "extract_images": extract_images,
               "workers": workers, "tables": tables, "document_files": False}
        try:
            job_payload = pickle.dumps(job)
            code, payload = run_bounded([sys.executable, "-c", launcher], job_payload,
                                        timeout=_remaining(deadline),
                                        max_bytes=settings.max_json_bytes + 1024,
                                        memory_mb=settings.isolation_memory_mb)
        except TimeoutError:
            raise TimeoutError("isolation_timeout") from None
        if code:
            raise RuntimeError("isolated_process_failed")
        _remaining(deadline)
        from ._result_validation import load_message
        try:
            message = load_message(payload)
            status = message["status"]
        except (KeyError, TypeError, json.JSONDecodeError, RecursionError, UnicodeError):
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
            result = _decode_result(message["result"], settings, expected_dpi=dpi)
        except (KeyError, TypeError, json.JSONDecodeError, RecursionError):
            raise RuntimeError("worker_result_invalid") from None
        # Enforce the same JSON ceiling as an ordinary exported result.
        _remaining(deadline)
        for _piece in _json_pieces(result, None, settings.max_json_bytes):
            _remaining(deadline)
        if output_dir is not None:
            _publish(result, staging, output_dir, settings, document_files, deadline=deadline)
        _remaining(deadline)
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
