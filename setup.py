# SPDX-License-Identifier: Apache-2.0
"""Build: the optional native layout core, and the bundled PDF engine where one exists.

Without a C compiler the package installs as pure Python. The engine binary (PDFium with
pdfium/sailing-text-extraction.patch) is not kept in the repository. A wheel gets it from
SAILING_PDF_ENGINE_BINARY, a local engine build under build/pdfium, or a copy staged in
the checkout; the checkout itself gets a staged copy for in-place use. A package without
it runs on an installed pypdfium2 instead (see sailing_pdf/_engine.py).
"""
import os
import platform
import shutil
import sys
from pathlib import Path

from setuptools import Extension, setup
from setuptools.command.build_py import build_py
from setuptools.dist import Distribution

ROOT = Path(__file__).resolve().parent
ENGINE_NAME = "sailing_pdfium.dll"
ENGINE_DIR = Path("sailing_pdf", "_pdfium", "_raw")
# The bundled bindings are generated for Windows x64, so only that engine can be bundled.
WINDOWS_X64 = sys.platform == "win32" and platform.machine().lower() in ("amd64", "x86_64")
LOCAL_ENGINE = ROOT / "build" / "pdfium" / "chromium-8076-sailing-win-x64" / "pdfium.dll"


def engine_source() -> Path | None:
    if not WINDOWS_X64:
        return None
    given = os.environ.get("SAILING_PDF_ENGINE_BINARY")
    candidates = [Path(given)] if given else [LOCAL_ENGINE, ROOT / ENGINE_DIR / ENGINE_NAME]
    return next((path for path in candidates if path.is_file()), None)


def copy_engine(target: Path) -> None:
    source = engine_source()
    if source is not None and source.resolve() != target.resolve():
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)


class BuildPyWithEngine(build_py):
    def run(self):
        super().run()
        copy_engine(Path(self.build_lib) / ENGINE_DIR / ENGINE_NAME)


class EngineDistribution(Distribution):
    def has_ext_modules(self):  # a bundled engine makes the wheel platform-specific
        return engine_source() is not None or super().has_ext_modules()


copy_engine(ROOT / ENGINE_DIR / ENGINE_NAME)  # in-place use of the checkout
# Results must match the pure-Python path bit for bit, so no fused multiply-add.
flags = ["/fp:precise"] if sys.platform == "win32" else ["-ffp-contract=off", "-fno-fast-math"]

setup(ext_modules=[Extension("sailing_pdf._native", ["sailing_pdf/_native.c"],
                             extra_compile_args=flags, optional=True)],
      cmdclass={"build_py": BuildPyWithEngine}, distclass=EngineDistribution)
