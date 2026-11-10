# SPDX-License-Identifier: Apache-2.0
"""Build: the optional native layout core, and the bundled PDF engine where one exists.

Without a C compiler the package installs as pure Python. The engine binary (PDFium with
pdfium/sailing-text-extraction.patch) is not kept in the repository. A wheel gets it from
SAILING_PDF_ENGINE_BINARY, a local engine build under build/pdfium (Windows x64), or a
copy staged in the checkout; the checkout itself gets a staged copy for in-place use.
The engine needs bindings generated for the same platform in sailing_pdf/_pdfium
(tools/vendor_pdfium.py). A wheel with the engine runs on it alone; anything built
without it (the sdist included) depends on pypdfium2 instead (see sailing_pdf/_engine.py).
"""
from __future__ import annotations

import json
import os
import platform
import shutil
import sys
import sysconfig
from pathlib import Path

from setuptools import Extension, setup
from setuptools.command.build_py import build_py
from setuptools.command.bdist_wheel import bdist_wheel
from setuptools.dist import Distribution

ROOT = Path(__file__).resolve().parent
ENGINE_DIR = Path("sailing_pdf", "_pdfium", "_raw")
LOCAL_ENGINE = ROOT / "build" / "pdfium" / "chromium-8076-sailing-win-x64" / "pdfium.dll"
BASE_REQUIREMENTS = ["Pillow>=10.0", "tesserocr==2.12.0"]
FALLBACK_ENGINE = "pypdfium2>=5.0,<6"


def target_platform() -> str:
    """The platform being built for, in pypdfium2's naming (cross builds included)."""
    name = sysconfig.get_platform().lower()  # e.g. win-amd64, linux-x86_64, macosx-11.0-arm64
    machine = name.rsplit("-", 1)[-1] if "-" in name else platform.machine().lower()
    cpu = {"amd64": "x64", "x86_64": "x64", "aarch64": "arm64", "arm64": "arm64"}.get(machine, machine)
    system = "windows" if name.startswith("win") else "darwin" if name.startswith("macosx") else "linux"
    return f"{system}_{cpu}"


def engine_name(system: str) -> str:
    return {"windows": "sailing_pdfium.dll", "darwin": "libsailing_pdfium.dylib"}.get(
        system, "libsailing_pdfium.so")


def bindings_platform() -> str | None:
    """The platform the vendored bindings are for (recorded by tools/vendor_pdfium.py)."""
    version = ROOT / ENGINE_DIR / "version.json"
    if not version.is_file():
        return None
    return json.loads(version.read_text(encoding="utf-8")).get("sailing_platform")


TARGET = target_platform()
ENGINE_NAME = engine_name(TARGET.split("_")[0])
BUILDING_SDIST = "sdist" in sys.argv


def engine_source() -> Path | None:
    if BUILDING_SDIST:
        return None
    given = os.environ.get("SAILING_PDF_ENGINE_BINARY")
    if given:
        if not Path(given).is_file():
            raise SystemExit(f"SAILING_PDF_ENGINE_BINARY does not exist: {given}")
        if bindings_platform() != TARGET:
            raise SystemExit(f"engine bindings are for {bindings_platform()}, not {TARGET}: "
                             "run tools/vendor_pdfium.py with this platform's pypdfium2 first")
        return Path(given)
    if bindings_platform() != TARGET:
        return None
    candidates = [LOCAL_ENGINE] if TARGET == "windows_x64" else []
    candidates.append(ROOT / ENGINE_DIR / ENGINE_NAME)
    return next((path for path in candidates if path.is_file()), None)


ENGINE = engine_source()


def copy_engine(target: Path) -> None:
    if ENGINE is not None and ENGINE.resolve() != target.resolve():
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ENGINE, target)


class BuildPyWithEngine(build_py):
    def run(self):
        super().run()
        copy_engine(Path(self.build_lib) / ENGINE_DIR / ENGINE_NAME)


class EngineDistribution(Distribution):
    def has_ext_modules(self):  # a bundled engine makes the wheel platform-specific
        return ENGINE is not None or super().has_ext_modules()


class WheelFromBuiltArtifacts(bdist_wheel):
    """A failed optional C build must not require a CPython ABI or platform."""

    def run(self):
        if not self.skip_build:
            self.run_command("build")
        extension = self.get_finalized_command("build_ext")
        built = [ext for ext in self.distribution.ext_modules or ()
                 if Path(extension.get_ext_fullpath(ext.name)).is_file()]
        self.distribution.ext_modules = built
        self._built_extensions = bool(built)
        self.root_is_pure = ENGINE is None and not built
        self.skip_build = True
        super().run()

    def get_tag(self):
        tag = super().get_tag()
        if not self.root_is_pure and not getattr(self, "_built_extensions", True):
            # A bundled PDFium library is platform-specific, but has no CPython ABI.
            return self.python_tag, "none", tag[2]
        return tag


copy_engine(ROOT / ENGINE_DIR / ENGINE_NAME)  # in-place use of the checkout
# Results must match the pure-Python path bit for bit, so no fused multiply-add.
flags = ["/fp:precise"] if sys.platform == "win32" else ["-ffp-contract=off", "-fno-fast-math"]
# The native core uses CPython's stable ABI, so one build (an abi3 wheel per platform)
# serves CPython 3.10 and every later version. Free-threaded builds have no stable ABI.
LIMITED_API = not sysconfig.get_config_var("Py_GIL_DISABLED")

setup(ext_modules=[Extension("sailing_pdf._native", ["sailing_pdf/_native.c"],
                             extra_compile_args=flags, optional=True, py_limited_api=LIMITED_API,
                             define_macros=[("Py_LIMITED_API", "0x030A0000")] if LIMITED_API else [])],
      options={"bdist_wheel": {"py_limited_api": "cp310"}} if LIMITED_API else {},
      install_requires=BASE_REQUIREMENTS + ([] if ENGINE is not None else [FALLBACK_ENGINE]),
      cmdclass={"build_py": BuildPyWithEngine, "bdist_wheel": WheelFromBuiltArtifacts},
      distclass=EngineDistribution)
