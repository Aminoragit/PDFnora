# SPDX-License-Identifier: Apache-2.0
"""Reused bundled-OCR helper: same replies as one-shot calls, same process bounds.

A stand-in ``tesserocr`` reports the configuration each request saw, so these
run without the native OCR runtime.
"""
import io
import os
import sys

import pytest
from pathlib import Path
from PIL import Image

from sailing_pdf import _ocr_service, _process

FAKE = r'''
import importlib.util, sys, time, types

class API:
    def __init__(self, path, lang, oem, psm):
        self.vars = {"tessedit_create_tsv": "0", "probe": "default", "pause": "0"}
        self.psm, self.lang = psm, lang

    def SetVariable(self, name, value):
        if name not in self.vars:
            return False
        self.vars[name] = value
        return True

    def GetVariableAsString(self, name):
        return self.vars.get(name)

    def SetPageSegMode(self, psm):
        self.psm = psm

    def SetImageBytes(self, raw, width, height, _bpp, _stride):
        self.size, self.sum = (width, height), sum(raw) % 9973

    def SetSourceResolution(self, dpi):
        self.dpi = dpi

    def GetTSVText(self, index):
        time.sleep(float(self.vars["pause"]))
        seen = "-".join((self.lang, str(self.psm), str(self.dpi), self.vars["probe"], str(self.sum)))
        return f"5\t{index + 1}\t1\t1\t1\t1\t0\t0\t{self.size[0]}\t{self.size[1]}\t90\t{seen}\n" + "x" * int(self.vars["pad"] if "pad" in self.vars else 0)

    def End(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.End()

sys.modules["tesserocr"] = types.SimpleNamespace(PyTessBaseAPI=API, tesseract_version=lambda: "fake")
spec = importlib.util.spec_from_file_location("helper", sys.argv.pop(1))
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)
raise SystemExit(helper.main())
'''


@pytest.fixture
def fake(tmp_path, monkeypatch):
    """Prefix of the stand-in helper and the real helper module it runs."""
    script = tmp_path / "fake_tesseract.py"
    script.write_text(FAKE, encoding="utf-8")
    module = str(Path(_ocr_service.__file__).with_name("_tesseract.py"))
    original = _ocr_service._Helper

    class Helper(original):  # the stand-in takes the real module as its first argument
        def __init__(self, prefix, env):
            super().__init__([*prefix, module], env)

    monkeypatch.setattr(_ocr_service, "_HELPER", str(script))
    monkeypatch.setattr(_ocr_service, "_Helper", Helper)
    monkeypatch.setenv("SAILING_PDF_OCR_REUSE", "1")
    _ocr_service.close_all()
    yield [sys.executable, str(script)], module
    _ocr_service.close_all()


def png(width, height, shade):
    buffer = io.BytesIO()
    Image.new("L", (width, height), shade).save(buffer, "PNG")
    return buffer.getvalue()


def request(prefix, psm, *variables, lang="eng", data=None, timeout=20, max_bytes=1 << 20):
    command = [*prefix, "stdin", "stdout", "-l", lang, "--oem", "1", "--psm", str(psm), "--dpi", "200"]
    for value in ("tessedit_create_tsv=1", *variables):
        command += ["-c", value]
    env = dict(os.environ, SAILING_PDF_OCR_PIXEL_LIMIT="4000000")
    payload = png(40 + psm, 30, 100 + psm) if data is None else data
    served = _ocr_service.run(command, payload, timeout=timeout, max_bytes=max_bytes, env=env)
    return served, (command, payload, env)


def one_shot(module, command, payload, env):
    return _process.run_bounded([command[0], command[1], module, *command[2:]], payload,
                                timeout=20, max_bytes=1 << 20, env=env)


def helpers():
    return [helper.process.pid for group in _ocr_service._idle.values() for helper in group]


def test_reused_helper_replies_as_one_shot_calls(fake):
    prefix, helper = fake
    replies, pids = [], []
    for psm, variables, lang in ((6, ("probe=first",), "eng"), (7, (), "eng"),
                                 (11, ("probe=third",), "kor+eng"), (6, (), "kor+eng")):
        served, call = request(prefix, psm, *variables, lang=lang)
        assert served == one_shot(helper, *call)
        replies.append(served[1].decode())
        pids.append(helpers())
    assert len({tuple(p) for p in pids}) == 1 and len(pids[0]) == 1  # one process served all
    assert "eng-7-200-default" in replies[1]  # the first request's variable was reset
    assert "kor+eng-6-200-default" in replies[3]


def test_failed_request_ends_its_helper_and_the_next_starts_fresh(fake):
    prefix, helper = fake
    request(prefix, 6)
    first = helpers()
    failed, call = request(prefix, 6, data=b"not an image")
    assert failed[0] == 1 and failed == one_shot(helper, *call)
    assert helpers() == []
    unknown, call = request(prefix, 6, "no_such_variable=1")
    assert unknown[0] == 1 and unknown == one_shot(helper, *call)
    served, _call = request(prefix, 6)
    assert served[0] == 0 and helpers() and helpers() != first


def test_deadline_and_output_limit_stop_the_helper(fake):
    psutil = pytest.importorskip("psutil")
    prefix, helper = fake
    with pytest.raises(TimeoutError, match="^process_timeout$"):
        request(prefix, 6, "pause=5", timeout=1.5)
    with pytest.raises(ValueError, match="^output_limit_exceeded$"):
        request(prefix, 6, max_bytes=40)
    assert helpers() == []
    alive = []
    for child in psutil.Process().children(recursive=True):
        try:
            if any("fake_tesseract" in part for part in child.cmdline()):
                alive.append(child)
        except psutil.NoSuchProcess:
            pass  # exited between the listing and the read: not alive
    assert alive == []


def test_a_replaced_process_runner_receives_every_call(fake, monkeypatch):
    prefix, helper = fake
    calls = []
    monkeypatch.setattr(_process, "run_bounded", lambda command, *_a, **_k: calls.append(command) or (0, b""))
    assert request(prefix, 6)[0] == (0, b"")
    assert len(calls) == 1 and helpers() == []

