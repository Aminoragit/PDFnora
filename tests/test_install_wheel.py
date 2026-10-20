# SPDX-License-Identifier: Apache-2.0
"""tools/install_wheel.py: only the wheel that fits this Python, OS and CPU is chosen."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parents[1] / "tools" / "install_wheel.py"
if not TOOL.is_file():
    pytest.skip("tools/install_wheel.py is not in this checkout", allow_module_level=True)
spec = importlib.util.spec_from_file_location("install_wheel", TOOL)
iw = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = iw  # dataclasses look the module up while it executes (Python 3.10)
spec.loader.exec_module(iw)

LINUX = "manylinux2014_{0}.manylinux_2_17_{0}.manylinux_2_28_{0}"
PLATFORMS = ("win_amd64", LINUX.format("x86_64"), LINUX.format("aarch64"),
             "macosx_13_0_arm64", "macosx_13_0_x86_64")


def names(version: str) -> list[str]:
    return [f"sailing_pdf-{version}-cp3{minor}-cp3{minor}-{plat}.whl"
            for minor in range(10, 16) for plat in PLATFORMS]


RELEASED = names("0.3.0") + names("0.3.1") + ["sailing_pdf-0.3.1.tar.gz", "other-1.0-py3-none-any.whl"]


@pytest.mark.parametrize("target, expected", [
    (iw.Target("cp311", "linux", "x86_64", glibc=(2, 35)),
     f"sailing_pdf-0.3.1-cp311-cp311-{LINUX.format('x86_64')}.whl"),
    (iw.Target("cp313", "linux", "aarch64", glibc=(2, 17)),
     f"sailing_pdf-0.3.1-cp313-cp313-{LINUX.format('aarch64')}.whl"),
    (iw.Target("cp312", "macos", "arm64", macos=(14, 5)), "sailing_pdf-0.3.1-cp312-cp312-macosx_13_0_arm64.whl"),
    (iw.Target("cp310", "macos", "x86_64", macos=(13, 0)), "sailing_pdf-0.3.1-cp310-cp310-macosx_13_0_x86_64.whl"),
    (iw.Target("cp315", "windows", "amd64"), "sailing_pdf-0.3.1-cp315-cp315-win_amd64.whl"),
])
def test_the_one_fitting_wheel_is_picked(target, expected):
    assert iw.pick(RELEASED, target) == expected
    assert [n for n in RELEASED if iw.fits(n, target)] == [expected.replace("0.3.1", "0.3.0"), expected]


@pytest.mark.parametrize("target", [
    iw.Target("cp311", "linux", "x86_64", glibc=(2, 12)),   # older than manylinux 2.17
    iw.Target("cp312", "macos", "arm64", macos=(12, 6)),    # the wheels need macOS 13
    iw.Target("cp39", "windows", "amd64"),                  # Python 3.9
    iw.Target("cp316", "linux", "x86_64", glibc=(2, 35)),   # no wheel yet
])
def test_no_wheel_fits(target):
    with pytest.raises(iw.Unsupported):
        iw.pick(RELEASED, target)


ABI3 = [f"sailing_pdf-0.3.3-cp310-abi3-{plat}.whl" for plat in PLATFORMS]


@pytest.mark.parametrize("python", ["cp310", "cp313", "cp315", "cp316"])
def test_one_stable_abi_wheel_serves_every_later_python(python):
    target = iw.Target(python, "linux", "x86_64", glibc=(2, 35))
    assert iw.pick(RELEASED + ABI3, target) == f"sailing_pdf-0.3.3-cp310-abi3-{LINUX.format('x86_64')}.whl"
    windows = iw.Target(python, "windows", "amd64")
    assert [n for n in ABI3 if iw.fits(n, windows)] == ["sailing_pdf-0.3.3-cp310-abi3-win_amd64.whl"]


def test_stable_abi_wheels_need_their_python_or_later():
    for target in (iw.Target("cp39", "windows", "amd64"), iw.Target("cp313", "macos", "arm64", macos=(12, 0))):
        with pytest.raises(iw.Unsupported):
            iw.pick(ABI3, target)
    assert not iw.fits("sailing_pdf-0.3.3-cp312-abi3-win_amd64.whl", iw.Target("cp311", "windows", "amd64"))
    # An older version-specific wheel stays reachable by version.
    target = iw.Target("cp313", "windows", "amd64")
    assert iw.pick(RELEASED + ABI3, target, "0.3.1") == "sailing_pdf-0.3.1-cp313-cp313-win_amd64.whl"


def test_a_version_can_be_chosen():
    target = iw.Target("cp311", "windows", "amd64")
    assert iw.pick(RELEASED, target, "0.3.0") == "sailing_pdf-0.3.0-cp311-cp311-win_amd64.whl"
    assert not iw.fits("sailing_pdf-0.3.1-cp311-cp311-win_amd64.whl", target, "0.3.0")


def test_this_interpreter_is_detected():
    target = iw.detect()
    assert target.python == f"cp{sys.version_info.major}{sys.version_info.minor}"
    assert target.system in ("windows", "linux", "macos")
    wheels = Path(__file__).resolve().parents[1] / "wheels"
    folders = sorted(wheels.glob("*/")) if wheels.is_dir() else []
    if folders:  # the repository keeps released wheels; one of them fits every CI platform
        assert iw.fits(iw.pick((p.name for p in folders[-1].glob("*.whl")), target), target)


def test_main_picks_from_a_folder(tmp_path, capsys):
    target = iw.detect()
    for name in RELEASED:
        (tmp_path / name).write_bytes(b"")
    if not any(iw.fits(n, target) for n in RELEASED):
        pytest.skip(f"no released platform matches {target.describe()}")
    assert iw.main(["--source", str(tmp_path), "--download-only"]) == 0
    out = capsys.readouterr().out
    assert iw.pick(RELEASED, target) in out and "0.3.0" not in out.splitlines()[0]


class _Server:
    """A GitHub stand-in: the API, and an asset URL that redirects to another host."""

    def __init__(self, payload: bytes, digest: str):
        self.seen: dict[str, str | None] = {}
        self.payload, self.digest = payload, digest
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                outer.seen[self.path] = self.headers.get("Authorization")
                if self.path.startswith("/repos/o/r/releases/tags/v0.3.1"):
                    body = json.dumps({"tag_name": "v0.3.1", "assets": [
                        {"name": n, "size": 4, "digest": f"sha256:{outer.digest}",
                         "url": f"{outer.api}/assets/{i}"} for i, n in enumerate(RELEASED)]}).encode()
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(body)
                elif self.path.startswith("/assets/"):
                    self.send_response(302)  # GitHub sends assets on to a storage host
                    self.send_header("Location", f"{outer.storage}/blob{self.path}")
                    self.end_headers()
                elif self.path.startswith("/blob/"):
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(outer.payload)
                else:
                    self.send_response(404)
                    self.end_headers()

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        port = self.httpd.server_address[1]
        self.api = f"http://127.0.0.1:{port}"
        self.storage = f"http://localhost:{port}"  # same server, different host name
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()


@pytest.fixture
def no_proxy(monkeypatch):
    monkeypatch.setattr(iw, "_OPENER", urllib.request.build_opener(
        urllib.request.ProxyHandler({}), iw._DropAuthorizationOnHostChange))


def test_release_download_checks_the_digest_and_keeps_the_token_on_github(tmp_path, no_proxy):
    payload = b"wheel bytes"
    server = _Server(payload, hashlib.sha256(payload).hexdigest())
    try:
        tag, assets = iw.release_assets("o/r", "0.3.1", "secret-token", api_url=server.api)
        target = iw.Target("cp311", "windows", "amd64")
        asset = next(a for a in assets if a["name"] == iw.pick((a["name"] for a in assets), target))
        path = iw.download(asset, tmp_path, "secret-token")
    finally:
        server.close()
    assert tag == "v0.3.1" and path.read_bytes() == payload
    assert path.name == "sailing_pdf-0.3.1-cp311-cp311-win_amd64.whl"
    assert len(list(tmp_path.iterdir())) == 1  # only the one wheel
    first, blob = next(p for p in server.seen if p.startswith("/assets/")), next(
        p for p in server.seen if p.startswith("/blob/"))
    assert server.seen[first] == "Bearer secret-token" and server.seen[blob] is None


def test_a_download_that_does_not_match_the_digest_is_discarded(tmp_path, no_proxy):
    server = _Server(b"tampered", hashlib.sha256(b"released").hexdigest())
    try:
        _, assets = iw.release_assets("o/r", "0.3.1", None, api_url=server.api)
        with pytest.raises(RuntimeError, match="SHA-256 mismatch"):
            iw.download(assets[0], tmp_path, None)
    finally:
        server.close()
    assert list(tmp_path.iterdir()) == []


def test_a_private_repository_without_a_token_says_so(no_proxy):
    server = _Server(b"", "")
    try:
        with pytest.raises(RuntimeError, match="GH_TOKEN"):
            iw.release_assets("o/r", "9.9.9", None, api_url=server.api)
    finally:
        server.close()
