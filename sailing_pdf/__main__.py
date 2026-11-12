# SPDX-License-Identifier: Apache-2.0
"""Local CLI. Passwords never appear in command-line arguments or error output."""
from __future__ import annotations

import argparse
import getpass
import json
import sys
from pathlib import Path

from . import Settings, __version__, extract

# Error codes the library can raise on a path this CLI reaches. Any other error is
# reported as pdf_extraction_failed, so messages never carry paths or document text.
# tests/test_cli.py fails when the library raises a code that is neither here nor
# listed there as unreachable from the CLI.
ERROR_CODES = {
    "pdf_not_found", "pdf_password_required", "pdf_password_invalid", "pdf_open_failed",
    "pdf_size_limit_exceeded", "page_limit_exceeded", "char_limit_exceeded",
    "invalid_dpi", "invalid_password", "invalid_page_size", "invalid_settings",
    "page_pixel_limit_exceeded", "image_pixel_limit_exceeded", "total_pixel_limit_exceeded",
    "image_limit_exceeded", "output_limit_exceeded", "invalid_output_directory",
    "output_directory_not_empty", "invalid_workers", "page_load_failed",
    "unsupported_image_format",
    "invalid_isolation", "isolation_timeout", "isolated_process_failed",
    "process_limits_unavailable", "worker_timeout", "ocr_unavailable", "ocr_failed",
    "ocr_timeout", "ocr_no_text", "ocr_pixel_limit_exceeded",
    # Worker processes (--workers > 1), isolated results and the shared export budget.
    "worker_process_failed", "worker_result_invalid", "asset_budget_unavailable",
    "invalid_asset_reservation",
    # Annotation budgets checked while loading a page.
    "annotation_object_limit_exceeded", "annotation_text_limit_exceeded",
    # PDFium object state that could not be restored after a temporary change.
    "image_matrix_restore_failed", "native_visibility_restore_failed",
    "native_visibility_restore_unconfirmed", "native_overprint_restore_failed",
    # Reading-order output contract.
    "reading_order_invalid", "reading_order_zone_reentered",
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Extract local PDFs with OCR and hierarchical reading order")
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--output-dir", "-o", type=Path,
                        help="New or empty directory for document.md, document.json, "
                             "page PNGs and embedded images")
    parser.add_argument("--format", choices=("markdown", "text", "json"), default="markdown",
                        help="stdout format when --output-dir is omitted")
    parser.add_argument("--dpi", type=int, default=96)
    parser.add_argument("--no-render", action="store_true", help="Do not render page PNGs")
    parser.add_argument("--no-images", action="store_true", help="Do not extract embedded images")
    parser.add_argument("--no-tables", action="store_true",
                        help="Skip table detection (fastest plain text)")
    parser.add_argument("--workers", type=int, default=1,
                        help="Worker processes for large documents (default 1)")
    parser.add_argument("--ocr", choices=("auto", "off", "force"), default="auto",
                        help="OCR image-dominated pages automatically, disable, or force")
    parser.add_argument("--ocr-languages", default="kor+eng", help="OCR languages (default: bundled Korean+English)")
    parser.add_argument("--ocr-psm", type=int, choices=(0, 3, 4, 6, 11, 13), default=0,
                        help="Tesseract page segmentation (0 selects automatically)")
    parser.add_argument("--no-ocr-refine", action="store_true",
                        help="Disable image-grounded word/punctuation/spacing refinement")
    parser.add_argument("--tesseract", default="auto", help="Optional external Tesseract path; default uses the pip runtime")
    parser.add_argument("--tessdata-dir", help="Optional custom language data; Korean+English are bundled")
    limits = parser.add_argument_group(
        "isolation and time limits",
        "--timeout and --memory-mb are enforced by the isolated process tree, so either one "
        "implies --isolated. Isolation contains crashes, run time and memory use; it is not a "
        "filesystem or network sandbox.")
    limits.add_argument("--isolated", action="store_true",
                        help="Run the whole extraction, PDF opening included, in a disposable "
                             "process tree that is killed at its deadline (defaults: 60 s, 512 MiB)")
    limits.add_argument("--timeout", type=float, metavar="SECONDS",
                        help="Hard deadline for the whole document; implies --isolated "
                             "(default 60 with --isolated)")
    limits.add_argument("--memory-mb", type=int, metavar="MIB",
                        help="Memory limit of the isolated process tree (Windows: whole tree, "
                             "POSIX: each process); implies --isolated (default 512 with --isolated)")
    limits.add_argument("--worker-timeout", type=float, metavar="SECONDS",
                        help="Limit for the worker processes of --workers > 1, counted from their "
                             "start; they are killed when it passes (default: none). Applies only "
                             "when the document has enough pages for workers and does not imply "
                             "--isolated; use --timeout for a whole-document limit")
    passwords = parser.add_mutually_exclusive_group()
    passwords.add_argument("--ask-password", action="store_true", help="Read a password interactively")
    passwords.add_argument("--password-stdin", action="store_true", help="Read one UTF-8 line from stdin")
    parser.add_argument("--version", action="version", version=__version__)
    args = parser.parse_args(argv)
    isolated = args.isolated or args.timeout is not None or args.memory_mb is not None
    given = {"isolation_timeout": args.timeout, "isolation_memory_mb": args.memory_mb}
    try:
        # Checked before any password prompt: a bad limit fails as invalid_settings.
        settings = Settings(ocr=args.ocr, ocr_languages=args.ocr_languages, ocr_psm=args.ocr_psm,
                            ocr_refine=not args.no_ocr_refine, tesseract_command=args.tesseract,
                            tessdata_dir=args.tessdata_dir, worker_timeout=args.worker_timeout,
                            **{name: value for name, value in given.items() if value is not None})
        password = ""
        if args.ask_password:
            password = getpass.getpass("PDF password: ")
        elif args.password_stdin:
            data = sys.stdin.buffer.readline(16_385)
            password = data.decode("utf-8").rstrip("\r\n")
        if len(password) > 4096:
            raise ValueError("invalid_password")
        result = extract(args.pdf, args.output_dir, dpi=args.dpi, password=password,
                         render_pages=not args.no_render, extract_images=not args.no_images,
                         workers=args.workers, tables=not args.no_tables, isolated=isolated,
                         settings=settings)
        if args.output_dir is not None:
            payload = json.dumps({"ok": True, "pages": len(result.pages)}, ensure_ascii=False)
        elif args.format == "json":
            payload = result.to_json()
        else:
            payload = result.text if args.format == "text" else result.markdown
        sys.stdout.buffer.write((payload + "\n").encode("utf-8"))
        return 0
    except Exception as error:
        code = str(error) if str(error) in ERROR_CODES else "pdf_extraction_failed"
        sys.stderr.write(json.dumps({"ok": False, "error": {"code": code}}) + "\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
