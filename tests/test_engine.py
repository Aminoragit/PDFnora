# SPDX-License-Identifier: Apache-2.0
"""Engine selection: the bundled pdfnora engine when present, else pypdfium2."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import pdfnora
from pdfnora import _engine
from pdfnora.paper_columnfix import _text_only_switch
from builders import single_column

PACKAGE_ROOT = str(Path(pdfnora.__file__).resolve().parents[1])
PROBE = """
import json, sys
sys.path.insert(0, sys.argv[1])
from pdfnora import _engine
print(json.dumps({"bundled": _engine.BUNDLED, "version": _engine.ENGINE_VERSION}))
"""


def probe(choice: str) -> subprocess.CompletedProcess:
    env = dict(os.environ, PDFNORA_ENGINE=choice)
    return subprocess.run([sys.executable, "-c", PROBE, PACKAGE_ROOT],
                          capture_output=True, text=True, env=env)


def test_bundled_engine_is_used_when_its_binary_is_present():
    binary = Path(_engine.__file__).with_name("_pdfium") / "_raw" / _engine.BINARY_NAME
    if os.environ.get("PDFNORA_ENGINE"):
        pytest.skip("engine chosen explicitly")
    assert _engine.BUNDLED == binary.is_file()
    if _engine.BUNDLED:
        assert _engine.ENGINE_VERSION.startswith("pdfnora-pdfium ")
        assert _text_only_switch() is not None  # the pdfnora engine parses text only on request
    else:
        assert _engine.ENGINE_VERSION.startswith("pypdfium2 ")


def test_engine_can_be_chosen_explicitly():
    pytest.importorskip("pypdfium2")  # wheels with the bundled engine do not install it
    fallback = probe("pypdfium2")
    assert fallback.returncode == 0, fallback.stderr
    assert json.loads(fallback.stdout) == {"bundled": False,
                                           "version": json.loads(fallback.stdout)["version"]}
    assert json.loads(fallback.stdout)["version"].startswith("pypdfium2 ")
    invalid = probe("mupdf")
    assert invalid.returncode != 0 and "PDFNORA_ENGINE" in invalid.stderr


def test_results_name_the_engine(pdf):
    single_column(pdf)
    result = pdfnora.extract(pdf, render_pages=False, extract_images=False)
    assert result.engine == "pdfium"
    assert result.engine_version == _engine.ENGINE_VERSION


TEXT_ONLY = """
import json, sys
preloaded = "PIL" in sys.modules  # already imported at startup, by sitecustomize or a .pth file
sys.path.insert(0, sys.argv[1])
import pdfnora
pages = pdfnora.analyze_pdf(sys.argv[2])
print(json.dumps({"preloaded": preloaded, "pages": len(pages), "pillow": "PIL" in sys.modules}))
"""


def test_text_extraction_does_not_load_pillow(pdf):
    # Pillow is needed for renders and images only; importing it cost about a quarter of
    # pdfnora's import time.
    single_column(pdf)
    process = subprocess.run([sys.executable, "-c", TEXT_ONLY, PACKAGE_ROOT, str(pdf)],
                             capture_output=True, text=True, timeout=60)
    assert process.returncode == 0, process.stderr
    result = json.loads(process.stdout)
    if result.pop("preloaded"):
        pytest.skip("this interpreter imports Pillow at startup (sitecustomize or a .pth file), "
                    "before pdfnora, so it cannot show whether pdfnora loads it")
    assert result == {"pages": 1, "pillow": False}


def test_engine_info_reports_the_running_setup():
    info = pdfnora.engine_info()
    assert info == {"version": pdfnora.__version__, "engine": _engine.ENGINE_VERSION,
                    "bundled_engine": _engine.BUNDLED,
                    "native_core": pdfnora.paper_columnfix._native is not None,
                    "text_only_parsing": _text_only_switch() is not None,
                    "text_editing": _engine.TEXT_EDITING}
    json.dumps(info)  # plain data, ready for a log line or a health check
