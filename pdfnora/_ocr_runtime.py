# SPDX-License-Identifier: Apache-2.0
"""Pip-installed OCR runtime and packaged language data; no runtime downloads."""
from __future__ import annotations

import importlib.util
import os
import shutil
import sys
from pathlib import Path

TESSDATA = Path(__file__).with_name('tessdata')
_native_unavailable = False


class _Command(list):
    """Argument prefix with per-selection provenance, without global request state."""

    def __init__(self, arguments, *, fallback=False):
        super().__init__(arguments)
        self.fallback = fallback


def external_command(command='tesseract'):
    executable = shutil.which(command)
    if executable is None and os.name == 'nt' and command == 'tesseract':
        for base in (os.environ.get('ProgramFiles'), os.environ.get('LOCALAPPDATA')):
            if base:
                for relative in ('Tesseract-OCR/tesseract.exe', 'Programs/Tesseract-OCR/tesseract.exe'):
                    candidate = Path(base, relative)
                    if candidate.is_file():
                        return [str(candidate)]
    return [executable] if executable else None


def command(settings):
    """Do not import a native OCR library into the PDF parser process."""
    if settings.tesseract_command != 'auto':
        return external_command(settings.tesseract_command)
    if not _native_unavailable and importlib.util.find_spec('tesserocr') is not None:
        return _Command([sys.executable, str(Path(__file__).with_name('_tesseract.py'))])
    external = external_command()
    return _Command(external, fallback=True) if external else None


def native_unavailable():
    # A managed host can block a new DLL. Keep that failure local to this process
    # and reuse an existing system runtime when one is already available.
    global _native_unavailable
    _native_unavailable = True
