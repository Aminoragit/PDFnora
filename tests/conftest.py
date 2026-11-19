# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import inspect
from pathlib import Path

import pytest

from builders import EMULATED


@pytest.fixture
def pdf(tmp_path: Path) -> Path:
    return tmp_path / "input.pdf"


if EMULATED:
    # Under qemu-user every step takes about ten times as long, so the default OCR
    # deadline cuts work short (an unfinished orientation search keeps a rotated scan
    # unread). Tests that set a deadline themselves are unaffected.
    from sailing_pdf import Settings

    _init = Settings.__init__
    _names = [parameter.name for parameter in inspect.signature(_init).parameters.values()
              if parameter.default is not inspect.Parameter.empty]
    _defaults = list(_init.__defaults__)
    _defaults[_names.index("ocr_timeout")] *= 10
    _init.__defaults__ = tuple(_defaults)
