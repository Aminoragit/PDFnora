# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture
def pdf(tmp_path: Path) -> Path:
    return tmp_path / "input.pdf"
