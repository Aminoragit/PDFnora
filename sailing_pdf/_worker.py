# SPDX-License-Identifier: Apache-2.0
"""Worker process for ``extract(workers=N)``: one PDFium instance per process.

Started as ``python -m sailing_pdf._worker`` rather than through
multiprocessing, so callers need no ``if __name__ == "__main__":`` guard. The
job (including any password) arrives on stdin and the JSON result leaves on
stdout; both pipes belong to the parent process only. In-memory input comes as
a private file the parent wrote once for all workers, or, when it could not,
as ``source_size`` raw bytes right after the pickled job. The parent rebuilds only
sailing_pdf's result classes from it, and errors travel as plain (kind, message)
strings rather than exception objects.
"""
from __future__ import annotations

import pickle
import json
import os
import sys


def run(job: dict) -> tuple:
    from .document import Document
    from .extraction import _Assets, extract_page

    with Document(job["source"], password=job["password"], settings=job["settings"]) as document:
        directory = job["directory"]
        budget = None
        if directory and job.get("asset_budget") is not None:
            from ._asset_budget import SharedAssetBudget
            budget = SharedAssetBudget(job["asset_budget"], deadline=job.get("deadline"))
        assets = _Assets(directory, document.settings, shared=True, budget=budget) if directory else None
        pages = []
        try:
            for index in job["pages"]:
                pages.append(extract_page(document, index, job["dpi"], assets,
                                          render_pages=job["render_pages"],
                                          extract_images=job["extract_images"],
                                          tables=job["tables"]))
            if assets is not None:
                assets.finish()
        except BaseException:
            if assets is not None:
                assets.finish(raise_errors=False)
                for target in assets.created:
                    target.unlink(missing_ok=True)
            raise
    if assets is None:
        return pages, [], 0, 0
    return pages, [path.name for path in assets.created], assets.pixels, assets.images


ERROR_KINDS = ("MemoryError", "KeyboardInterrupt", "ValueError", "TypeError", "OSError",
               "RuntimeError")


def report(error: BaseException) -> tuple[str, str]:
    """The nearest error kind the parent re-raises, and the message (an error code)."""
    kind = next((cls.__name__ for cls in type(error).__mro__ if cls.__name__ in ERROR_KINDS),
                "RuntimeError")
    return kind, str(error)


def main() -> None:
    if os.name != "nt":
        os.environ["_SAILING_PDF_GROUP"] = str(os.getpgrp())
    try:
        from .extraction import DocumentResult, ENGINE_VERSION

        job = pickle.load(sys.stdin.buffer)  # Trusted parent input only.
        if job["source"] is None:
            # pickle.load stops right after the job, where the PDF bytes start.
            job["source"] = sys.stdin.buffer.read(job["source_size"])
            if len(job["source"]) != job["source_size"]:
                raise RuntimeError("worker_process_failed")
        pages, created, pixels, images = run(job)
        result = DocumentResult(job["dpi"], tuple(pages), ENGINE_VERSION)
        payload = ('{"status":"ok","result":' + result.to_json(
            indent=None, max_bytes=job["settings"].max_json_bytes)
            + ',"created":' + json.dumps(created) + ',"pixels":' + str(pixels)
            + ',"images":' + str(images) + '}')
        data = payload.encode("utf-8")
    except BaseException as error:  # Reported to the parent, which re-raises it.
        from ._isolated import _CODE

        kind, message = report(error)
        if not _CODE.fullmatch(message):
            message = "pdf_extraction_failed"
        data = json.dumps(dict(status="error", kind=kind, code=message)).encode("utf-8")
    sys.stdout.buffer.write(data)
    sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
