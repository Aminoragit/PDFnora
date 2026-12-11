# SPDX-License-Identifier: Apache-2.0
"""Strict parallel-worker JSON schema on a frozen actual table page."""

from copy import deepcopy
import hashlib
import json
from pathlib import Path

import pytest
import pdfnora
from pdfnora import extraction

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def envelope():
    path = ROOT / "docs/web-real-worker-result-reference.json"
    assert hashlib.sha256(path.read_bytes()).hexdigest() == (
        "43cc492e8ee82065b76d939f447e4d379df16df0fb10667e8ec29a9a21ddd38b"
    )
    return dict(status="ok", result=json.loads(path.read_text(encoding="utf-8"))["result"],
                created=[], pixels=0, images=0)


@pytest.mark.parametrize("fault", ["nan_coordinate", "negative_budget", "unassigned_page"])
def test_invalid_parallel_result_is_rejected(envelope, fault):
    expected = [1]
    if fault == "nan_coordinate":
        envelope["result"]["pages"][0]["width"] = float("nan")
    elif fault == "negative_budget":
        envelope["pixels"] = -1
    else:
        expected = [23]
    with pytest.raises(ValueError, match="^worker_result_invalid$"):
        extraction._worker_result(json.dumps(envelope).encode(), pdfnora.Settings(), expected_pages=expected)


def test_actual_parallel_page_keeps_original_number_and_complete_metadata(envelope):
    expected = deepcopy(envelope["result"]["pages"][0])
    expected["number"] = 23
    envelope["result"]["pages"][0]["number"] = 23
    status, (pages, names, pixels, images) = extraction._worker_result(
        json.dumps(envelope).encode(), pdfnora.Settings(), expected_pages=[23],
    )
    assert status == "ok" and (names, pixels, images) == ([], 0, 0)
    assert json.loads(json.dumps(pages[0].to_dict())) == expected
