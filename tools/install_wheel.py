#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Download and install only the sailing_pdf wheel that fits this Python, OS and CPU.

    python install_wheel.py [--version X.Y.Z] [--source DIR] [--download-only] [--dest DIR]

Run it with the interpreter that should get sailing_pdf (a venv's python, for example).
The wheel is chosen from that interpreter's CPython version, the operating system, the CPU
and, on Linux and macOS, the glibc and macOS versions. Nothing else is downloaded. A
stable-ABI wheel (``cp310-abi3``, one per platform from 0.3.3 on) fits CPython 3.10 and later.

Sources:
- the repository's GitHub release (default): one wheel is downloaded and its SHA-256 is
  checked against the digest GitHub reports. The repository is private, so the token is
  read from GH_TOKEN (or GITHUB_TOKEN); it is never printed, and it is not sent on to the
  storage host a download redirects to;
- a local folder (--source wheels/0.3.1, or any folder of sailing_pdf wheels): the
  matching wheel is picked from it, without network access.

The wheel is installed with this interpreter's pip unless --download-only is given.
Exit codes: 0 success, 1 failure, 2 no wheel for this system or invalid use.
Only the Python standard library is used, so this runs before anything is installed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

REPOSITORY = "Aminoragit/sailing_pdf"
API_URL = "https://api.github.com"
PROJECT = "sailing_pdf"
WHEEL = re.compile(r"^(?P<name>[^-]+)-(?P<version>[^-]+)(?:-\d[^-]*)?-(?P<py>[^-]+)-(?P<abi>[^-]+)"
                   r"-(?P<plat>[^-]+)\.whl$")
MANYLINUX_ALIASES = {"manylinux1": (2, 5), "manylinux2010": (2, 12), "manylinux2014": (2, 17)}


class Unsupported(Exception):
    """This interpreter or system has no sailing_pdf wheel."""


@dataclass(frozen=True)
class Target:
    """What a wheel must match: CPython version, OS, CPU and the C library or macOS version."""

    python: str                       # e.g. "cp311"
    system: str                       # "windows", "linux" or "macos"
    machine: str                      # "amd64", "x86_64", "aarch64" or "arm64"
    glibc: tuple[int, int] | None = None
    macos: tuple[int, int] | None = None

    def describe(self) -> str:
        extra = (f" glibc {self.glibc[0]}.{self.glibc[1]}" if self.glibc else
                 f" macOS {self.macos[0]}.{self.macos[1]}" if self.macos else "")
        return f"{self.python} {self.system} {self.machine}{extra}"


def _version_pair(text: str) -> tuple[int, int] | None:
    match = re.match(r"(\d+)\.(\d+)", text or "")
    return (int(match.group(1)), int(match.group(2))) if match else None


def detect() -> Target:
    """The target of the running interpreter; Unsupported when no wheel can fit it."""
    if sys.implementation.name != "cpython":
        raise Unsupported(f"{sys.implementation.name} is not CPython")
    if sysconfig.get_config_var("Py_GIL_DISABLED"):
        raise Unsupported("free-threaded CPython builds have no wheel")
    if sys.maxsize <= 2**32:
        raise Unsupported("32-bit Python has no wheel")
    python = f"cp{sys.version_info.major}{sys.version_info.minor}"
    machine = platform.machine().lower()
    if sys.platform == "win32":
        if machine not in ("amd64", "x86_64"):
            raise Unsupported(f"Windows on {machine} has no wheel")
        return Target(python, "windows", "amd64")
    if sys.platform == "darwin":
        if machine not in ("arm64", "x86_64"):
            raise Unsupported(f"macOS on {machine} has no wheel")
        return Target(python, "macos", machine, macos=_version_pair(platform.mac_ver()[0]))
    if sys.platform.startswith("linux"):
        machine = {"arm64": "aarch64", "amd64": "x86_64"}.get(machine, machine)
        if machine not in ("x86_64", "aarch64"):
            raise Unsupported(f"Linux on {machine} has no wheel")
        libc, version = platform.libc_ver()
        if libc != "glibc":
            raise Unsupported("Linux without glibc (musl, for example) has no wheel")
        return Target(python, "linux", machine, glibc=_version_pair(version))
    raise Unsupported(f"{sys.platform} has no wheel")


def _platform_fits(tag: str, target: Target) -> bool:
    if target.system == "windows":
        return tag == "win_amd64"
    if target.system == "linux":
        match = re.fullmatch(r"manylinux_(\d+)_(\d+)_(\w+)", tag)
        if match:
            needed, arch = (int(match.group(1)), int(match.group(2))), match.group(3)
        else:
            alias, _, arch = tag.partition("_")
            if alias not in MANYLINUX_ALIASES:
                return False
            needed = MANYLINUX_ALIASES[alias]
        return arch == target.machine and target.glibc is not None and target.glibc >= needed
    match = re.fullmatch(r"macosx_(\d+)_(\d+)_(\w+)", tag)
    if not match:
        return False
    arch = match.group(3)
    needed = (int(match.group(1)), int(match.group(2)))
    return (arch == target.machine or arch == "universal2") and (
        target.macos is not None and target.macos >= needed)


def _cpython(tag: str) -> tuple[int, int] | None:
    match = re.fullmatch(r"cp(\d)(\d+)", tag)
    return (int(match.group(1)), int(match.group(2))) if match else None


def _python_fits(py_tags: list[str], abi: str, python: str) -> bool:
    if abi == "abi3":  # the stable ABI: built for one CPython, runs on every later one
        wanted = _cpython(python)
        return wanted is not None and any(
            (built := _cpython(tag)) is not None and built[0] == wanted[0] and built <= wanted
            for tag in py_tags)
    return python in py_tags and abi == python


def fits(filename: str, target: Target, version: str | None = None) -> bool:
    """Whether the wheel file ``filename`` installs on ``target`` (and is ``version``)."""
    match = WHEEL.match(filename)
    if not match or match.group("name").lower() != PROJECT:
        return False
    if version is not None and match.group("version") != version:
        return False
    if not _python_fits(match.group("py").split("."), match.group("abi"), target.python):
        return False
    return any(_platform_fits(tag, target) for tag in match.group("plat").split("."))


def _version_key(version: str) -> tuple:
    return tuple(int(part) if part.isdigit() else part for part in re.split(r"[.+-]", version))


def pick(filenames, target: Target, version: str | None = None) -> str:
    """The newest wheel among ``filenames`` that fits ``target``; Unsupported if none does."""
    found = [name for name in filenames if fits(name, target, version)]
    if not found:
        wanted = f" {version}" if version else ""
        raise Unsupported(f"no sailing_pdf{wanted} wheel fits {target.describe()}")
    # Newest version first; for one version, a wheel built for this exact Python wins.
    return max(found, key=lambda name: (_version_key(WHEEL.match(name).group("version")),
                                        WHEEL.match(name).group("abi") == target.python))


class _DropAuthorizationOnHostChange(urllib.request.HTTPRedirectHandler):
    """GitHub sends asset downloads on to a storage host, which must not get the token."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and urllib.parse.urlsplit(newurl).netloc != urllib.parse.urlsplit(
                req.full_url).netloc:
            new.remove_header("Authorization")
        return new


_OPENER = urllib.request.build_opener(_DropAuthorizationOnHostChange)


def _request(url: str, token: str | None, accept: str):
    headers = {"Accept": accept, "User-Agent": "sailing_pdf-install-wheel"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return _OPENER.open(urllib.request.Request(url, headers=headers), timeout=60)


def release_assets(repository: str, version: str | None, token: str | None,
                   api_url: str = API_URL) -> tuple[str, list[dict]]:
    """(tag, assets) of release v``version``, or of the newest release with wheels."""
    try:
        if version:
            with _request(f"{api_url}/repos/{repository}/releases/tags/v{version}", token,
                          "application/vnd.github+json") as response:
                releases = [json.load(response)]
        else:
            with _request(f"{api_url}/repos/{repository}/releases?per_page=30", token,
                          "application/vnd.github+json") as response:
                releases = [r for r in json.load(response) if not r.get("draft")]
    except urllib.error.HTTPError as error:
        if error.code in (401, 403, 404):
            hint = "" if token else " The repository is private: set GH_TOKEN to a token that can read it."
            raise RuntimeError(f"release not found or not accessible (HTTP {error.code}).{hint}") from None
        raise RuntimeError(f"GitHub API request failed (HTTP {error.code})") from None
    releases = [r for r in releases if any(a["name"].endswith(".whl") for a in r.get("assets", []))]
    if not releases:
        raise RuntimeError("no release with wheels found")
    newest = max(releases, key=lambda r: _version_key(r["tag_name"].lstrip("v")))
    return newest["tag_name"], newest["assets"]


def download(asset: dict, dest: Path, token: str | None) -> Path:
    """Download one release asset to ``dest`` and check its SHA-256 against GitHub's digest."""
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / asset["name"]
    partial = target.with_name(target.name + ".part")
    digest = hashlib.sha256()
    try:
        with _request(asset["url"], token, "application/octet-stream") as response, \
                partial.open("wb") as stream:
            for chunk in iter(lambda: response.read(1 << 20), b""):
                digest.update(chunk)
                stream.write(chunk)
    except urllib.error.HTTPError as error:
        partial.unlink(missing_ok=True)
        raise RuntimeError(f"download failed (HTTP {error.code})") from None
    expected = (asset.get("digest") or "").removeprefix("sha256:")
    if expected and digest.hexdigest() != expected:
        partial.unlink(missing_ok=True)
        raise RuntimeError(f"SHA-256 mismatch for {asset['name']}: the download is not the released file")
    if not expected:
        print(f"warning: GitHub reported no digest; SHA-256 is {digest.hexdigest()}", file=sys.stderr)
    os.replace(partial, target)
    return target


def install(wheel: Path, pip_args: list[str]) -> int:
    return subprocess.call([sys.executable, "-m", "pip", "install", *pip_args, str(wheel)])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--version", help="sailing_pdf version, e.g. 0.3.1 (default: newest release)")
    parser.add_argument("--source", type=Path, help="pick from this folder of wheels instead of GitHub")
    parser.add_argument("--repository", default=REPOSITORY, help=f"GitHub repository (default {REPOSITORY})")
    parser.add_argument("--api-url", default=API_URL, help=argparse.SUPPRESS)
    parser.add_argument("--dest", type=Path, help="keep the downloaded wheel in this folder")
    parser.add_argument("--download-only", action="store_true", help="download, do not install")
    parser.add_argument("--show", action="store_true", help="print the detected system and exit")
    parser.add_argument("--pip-arg", action="append", default=[], help="extra argument for pip install")
    args = parser.parse_args(argv)

    try:
        target = detect()
    except Unsupported as error:
        print(f"no wheel for this system: {error}. Install from source (pip install .) to use the "
              "pypdfium2 engine instead.", file=sys.stderr)
        return 2
    if args.show:
        print(target.describe())
        return 0
    try:
        if args.source is not None:
            name = pick((p.name for p in args.source.glob("*.whl")), target, args.version)
            wheel = args.source / name
            print(f"{target.describe()}: {name} (from {args.source})")
        else:
            token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
            tag, assets = release_assets(args.repository, args.version, token, args.api_url)
            name = pick((a["name"] for a in assets), target, args.version)
            asset = next(a for a in assets if a["name"] == name)
            dest = args.dest or Path(tempfile.mkdtemp(prefix="sailing_pdf-wheel-"))
            print(f"{target.describe()}: {name} ({tag}, {asset.get('size', 0) / 1e6:.1f} MB)")
            wheel = download(asset, dest, token)
    except Unsupported as error:
        print(error, file=sys.stderr)
        return 2
    except (RuntimeError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    if args.download_only:
        print(wheel)
        return 0
    code = install(wheel, args.pip_arg)
    if args.source is None and args.dest is None:
        shutil.rmtree(wheel.parent, ignore_errors=True)
    return 0 if code == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
