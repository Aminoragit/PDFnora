# SPDX-License-Identifier: Apache-2.0
"""Local CLI. Passwords never appear in command-line arguments or error output."""
from __future__ import annotations

import argparse
import getpass
import json
import logging
import sys
from pathlib import Path

from . import __version__, extract

ERROR_CODES = {
    "pdf_not_found", "pdf_password_required", "pdf_password_invalid", "pdf_open_failed",
    "pdf_size_limit_exceeded", "page_limit_exceeded", "char_limit_exceeded",
    "invalid_dpi", "invalid_password", "invalid_page_size", "invalid_settings",
    "page_pixel_limit_exceeded", "image_pixel_limit_exceeded", "total_pixel_limit_exceeded",
    "image_limit_exceeded", "output_limit_exceeded", "invalid_output_directory",
    "output_directory_not_empty", "invalid_workers", "page_load_failed",
    "unsupported_image_format",
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Extract local PDFs with two-column reading order")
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
    passwords = parser.add_mutually_exclusive_group()
    passwords.add_argument("--ask-password", action="store_true", help="Read a password interactively")
    passwords.add_argument("--password-stdin", action="store_true", help="Read one UTF-8 line from stdin")
    parser.add_argument("--version", action="version", version=__version__)
    args = parser.parse_args(argv)
    # stderr carries only the JSON error; pdfminer's parser warnings would leak there.
    logging.getLogger("pdfminer").setLevel(logging.ERROR)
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
                         workers=args.workers, tables=not args.no_tables)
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
