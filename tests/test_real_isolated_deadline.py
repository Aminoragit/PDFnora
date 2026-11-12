# SPDX-License-Identifier: Apache-2.0
"""Shared isolation deadline with pinned real input and frozen real worker data."""

import hashlib
import io
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import sailing_pdf
from sailing_pdf import _isolated
from cache_files import cached

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def reference():
    path = ROOT / "docs/web-real-worker-result-reference.json"
    assert hashlib.sha256(path.read_bytes()).hexdigest() == (
        "418a2286c178614c74cddb1bde76c3e3c5c109c6424aa50a9f7b679c29f7bdab"
    )
    return json.loads(path.read_text(encoding="utf-8"))["result"]


@pytest.fixture
def real_input():
    path = cached("web-real-corpus/tempo-paired.pdf")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == (
        "628567964c4cec8c36fc1fe2a9d10de6321b9a7dbaffd9563bdea7a03caccee7"
    )
    return path


def _clock(monkeypatch):
    clock = {"now": 0.0}
    monkeypatch.setattr(_isolated, "time", SimpleNamespace(monotonic=lambda: clock["now"]), raising=False)
    return clock


def test_source_preparation_is_deducted_from_worker_timeout(monkeypatch, real_input, reference):
    clock = _clock(monkeypatch)
    original = _isolated.read_source
    observed = []

    def prepared(*args, **kwargs):
        result = original(*args, **kwargs)
        clock["now"] = 4.0
        return result

    def worker(*_args, **kwargs):
        observed.append(kwargs["timeout"])
        return 0, json.dumps({"status": "ok", "result": reference}).encode()

    monkeypatch.setattr(_isolated, "read_source", prepared)
    monkeypatch.setattr(_isolated, "run_bounded", worker)
    result = sailing_pdf.extract_isolated(real_input, settings=sailing_pdf.Settings(isolation_timeout=10))
    assert observed == [6.0]
    assert json.loads(result.to_json()) == reference


def test_expired_stream_stops_after_current_read_and_never_starts_worker(monkeypatch, real_input):
    clock = _clock(monkeypatch)

    class SlowSource(io.BytesIO):
        calls = 0

        def read(self, size=-1):
            self.calls += 1
            result = super().read(size)
            clock["now"] = 11.0
            return result

    source = SlowSource(real_input.read_bytes())

    def forbidden(*_args, **_kwargs):
        raise AssertionError("expired input preparation started a worker")

    monkeypatch.setattr(_isolated, "run_bounded", forbidden)
    with pytest.raises(TimeoutError, match="^isolation_timeout$"):
        sailing_pdf.extract_isolated(source, settings=sailing_pdf.Settings(isolation_timeout=10))
    assert source.calls == 1
    assert not source.closed


@pytest.mark.parametrize("phase", ["serialize", "decode"])
def test_expired_parent_stage_does_not_publish(monkeypatch, tmp_path, real_input, reference, phase):
    clock = _clock(monkeypatch)
    if phase == "serialize":
        original = _isolated.pickle.dumps

        def serialize(*args, **kwargs):
            result = original(*args, **kwargs)
            clock["now"] = 11.0
            return result

        monkeypatch.setattr(_isolated.pickle, "dumps", serialize)
    else:
        original = _isolated._decode_result

        def decode(*args, **kwargs):
            result = original(*args, **kwargs)
            clock["now"] = 11.0
            return result

        monkeypatch.setattr(_isolated, "_decode_result", decode)

    def worker(*_args, **_kwargs):
        assert phase != "serialize", "expired serialization started a worker"
        return 0, json.dumps({"status": "ok", "result": reference}).encode()

    monkeypatch.setattr(_isolated, "run_bounded", worker)
    output = tmp_path / "result"
    with pytest.raises(TimeoutError, match="^isolation_timeout$"):
        sailing_pdf.extract_isolated(real_input, output, settings=sailing_pdf.Settings(isolation_timeout=10))
    assert not output.exists()
