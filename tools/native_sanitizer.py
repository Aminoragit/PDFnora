# SPDX-License-Identifier: Apache-2.0
"""Run the native-core tests under AddressSanitizer and UBSan in a Linux container.

    python tools/native_sanitizer.py [--image python:3.12-slim] [--iterations N]
                                     [--source PATH] [--site DIR] [--no-control]

Docker compiles sailing_pdf/_native.c (or --source) with gcc -fsanitize=address,undefined
into a copy of the package inside the container (the checkout is mounted read-only and
never changes), then runs tests/test_native_differential.py and tests/test_native.py with
the ASan runtime preloaded. CPython itself is not instrumented: PYTHONMALLOC=malloc sends
its allocations, the core's buffers and objects included, through the interposed malloc,
and leak detection is off. A report halts the process (exit status 86 for ASan, 87 for
UBSan); one in a subprocess the tests start fails that test. Positive controls first
check that an out-of-bounds write and a signed overflow in a throwaway library are
reported; --no-control skips them.

SAILING_PDF_FUZZ_ITERATIONS=N in the container scales the fuzz cases (--iterations).
Needs Docker with a Linux engine, and network access for apt (gcc) and pip (pytest,
reportlab, pypdfium2, Pillow). --site adds a Linux site-packages directory for the image's
Python to the path first, so packages already there are not downloaded.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TESTS = ("conftest.py", "builders.py", "test_native.py", "test_native_differential.py")
REQUIREMENTS = ("pytest", "reportlab", "pypdfium2==5.14.0", "Pillow")  # the engine's pypdfium2

SCRIPT = r"""
set -eu
export DEBIAN_FRONTEND=noninteractive PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_ROOT_USER_ACTION=ignore
apt-get update -qq >/dev/null && apt-get install -y -qq --no-install-recommends gcc libc6-dev >/dev/null
if [ -d /deps ]; then export PYTHONPATH=/deps; fi
missing=$(python - "$@" <<'EOF'
import importlib.util, sys
names = {"pytest": "pytest", "reportlab": "reportlab", "pypdfium2": "pypdfium2", "pillow": "PIL"}
print(" ".join(r for r in sys.argv[1:] if importlib.util.find_spec(names[r.split("=")[0].lower()]) is None))
EOF
)
if [ -n "$missing" ]; then python -m pip install -q $missing; fi

mkdir -p /work/tests /work/control
cp -r /src/sailing_pdf /work/sailing_pdf
find /work/sailing_pdf -name __pycache__ -prune -exec rm -rf {} +
rm -f /work/sailing_pdf/_native*.pyd /work/sailing_pdf/_native*.so
for name in $TESTS; do cp "/src/tests/$name" /work/tests/; done
include=$(python -c "import sysconfig; print(sysconfig.get_paths()['include'])")
flags="-O1 -g -fno-omit-frame-pointer -fsanitize=address,undefined -fno-sanitize-recover=all"
# As setup.py builds it: the stable ABI, no floating-point contraction.
gcc -shared -fPIC $flags -ffp-contract=off -fno-fast-math -Wall -Wextra -DPy_LIMITED_API=0x030A0000 \
    -I"$include" "$SOURCE" -o /work/sailing_pdf/_native.abi3.so
gcc --version | head -n 1
python --version
sha256sum "$SOURCE" /work/sailing_pdf/_native.abi3.so

export PYTHONMALLOC=malloc LD_PRELOAD="$(gcc -print-file-name=libasan.so)"
export ASAN_OPTIONS=detect_leaks=0:halt_on_error=1:exitcode=86:detect_stack_use_after_return=1:check_initialization_order=1:strict_string_checks=1
export UBSAN_OPTIONS=print_stacktrace=1:halt_on_error=1:exitcode=87
if [ "$CONTROL" = 1 ]; then
    cat > /work/control/control.c <<'EOF'
#include <stdlib.h>
int heap_overflow(int n) { char *p = malloc(n); p[n] = 1; int v = p[0]; free(p); return v; }
int signed_overflow(int x) { return x + 1; }
EOF
    gcc -shared -fPIC -O0 -g -fsanitize=address /work/control/control.c -o /work/control/asan.so
    gcc -shared -fPIC -O0 -g -fsanitize=undefined -fno-sanitize-recover=all /work/control/control.c \
        -o /work/control/ubsan.so
    for control in "asan.so heap_overflow 8 heap-buffer-overflow" \
                   "ubsan.so signed_overflow 2147483647 signed-integer-overflow"; do
        set -- $control
        if python -c "import ctypes; ctypes.CDLL('/work/control/$1').$2($3)" 2>/work/control/report; then
            echo "positive control $2: no report, so the sanitizer is not active" >&2; exit 1
        fi
        grep -m 1 -e "$4" -e "${4//-/ }" /work/control/report
    done
fi
cd /work
python -c "import sailing_pdf.paper_columnfix as p; print('native core:', p._native.__file__)"
# --capture=sys: a report written to stderr by the test process itself stays visible; reports
# of the subprocesses the tests start come back in their failure messages.
python -m pytest tests/test_native_differential.py tests/test_native.py -q -p no:cacheprovider --capture=sys
"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--image", default="python:3.12-slim", help="a Debian-based CPython image")
    parser.add_argument("--iterations", type=int, default=1, help="SAILING_PDF_FUZZ_ITERATIONS")
    parser.add_argument("--source", type=Path, default=ROOT / "sailing_pdf" / "_native.c",
                        help="the _native.c to build (default: the checkout's)")
    parser.add_argument("--site", type=Path, help="Linux site-packages with the test requirements")
    parser.add_argument("--no-control", action="store_true", help="skip the positive control")
    args = parser.parse_args()
    source = args.source.resolve()
    command = ["docker", "run", "--rm", "-v", f"{ROOT}:/src:ro", "-v", f"{source.parent}:/source:ro",
               "-e", f"SAILING_PDF_FUZZ_ITERATIONS={args.iterations}", "-e", f"TESTS={' '.join(TESTS)}",
               "-e", f"SOURCE=/source/{source.name}", "-e", f"CONTROL={0 if args.no_control else 1}"]
    if args.site:
        command += ["-v", f"{args.site.resolve()}:/deps:ro"]
    command += [args.image, "bash", "-c", SCRIPT, "sanitizer", *REQUIREMENTS]
    return subprocess.run(command, check=False).returncode


if __name__ == "__main__":
    sys.exit(main())
