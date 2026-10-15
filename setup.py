# SPDX-License-Identifier: Apache-2.0
"""Optional native layout core. Without a C compiler the package installs as pure Python."""
import sys

from setuptools import Extension, setup

# Results must match the pure-Python path bit for bit, so no fused multiply-add.
flags = ["/fp:precise"] if sys.platform == "win32" else ["-ffp-contract=off", "-fno-fast-math"]

setup(ext_modules=[Extension("sailing_pdf._native", ["sailing_pdf/_native.c"],
                             extra_compile_args=flags, optional=True)])
