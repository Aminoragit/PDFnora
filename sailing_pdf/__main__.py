# SPDX-License-Identifier: Apache-2.0
"""Local CLI. Passwords never appear in command-line arguments or error output."""
from __future__ import annotations

import argparse
import getpass
import json
import sys
from pathlib import Path

from . import Settings, __version__, extract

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
    parser.add_argument("--isolated", action="store_true", help="Parse in a disposable process tree")
    parser.add_argument("--timeout", type=float, default=60, help="Isolation deadline in seconds")
    parser.add_argument("--memory-mb", type=int, default=512, help="Isolated memory limit in MiB")
    passwords = parser.add_mutually_exclusive_group()
    passwords.add_argument("--ask-password", action="store_true", help="Read a password interactively")
    passwords.add_argument("--password-stdin", action="store_true", help="Read one UTF-8 line from stdin")
    parser.add_argument("--version", action="version", version=__version__)
    args = parser.parse_args(argv)
    try:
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
                         workers=args.workers, tables=not args.no_tables, isolated=args.isolated,
                         settings=Settings(ocr=args.ocr, ocr_languages=args.ocr_languages,
                                           ocr_psm=args.ocr_psm,
                                           ocr_refine=not args.no_ocr_refine,
                                           tesseract_command=args.tesseract,
                                           tessdata_dir=args.tessdata_dir,
                                           isolation_timeout=args.timeout,
                                           isolation_memory_mb=args.memory_mb))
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
