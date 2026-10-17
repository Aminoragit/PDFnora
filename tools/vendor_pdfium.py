# SPDX-License-Identifier: Apache-2.0
"""Regenerate sailing_pdf's PDF engine package, ``sailing_pdf/_pdfium``.

The engine is sailing's own PDFium build (see pdfium/README.md) with Python bindings and
helpers taken from pypdfium2 (Apache-2.0 OR BSD-3-Clause) under a private package name,
so that it never collides with a pypdfium2 the application loads itself.

    python tools/vendor_pdfium.py [--from SITE_PACKAGES]

The source must be the pypdfium2 release whose PDFium build matches the engine binary
(pypdfium2 5.14.0 for PDFium 156.0.8076.0). The engine binary itself is not part of the
source tree: setup.py places it next to the bindings when a wheel is built.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "sailing_pdf" / "_pdfium"
ENGINE_NAME = "sailing_pdfium"  # file name stem of the engine binary
PDFIUM_BUILD = 8076

# Package renames: pypdfium2's own top-level packages become private subpackages.
RENAMES = (
    ("pypdfium2_raw", "sailing_pdf._pdfium._raw"),
    ("pypdfium2_cfg", "sailing_pdf._pdfium._cfg"),
    ("pypdfium2", "sailing_pdf._pdfium"),
)
IMPORT_LINE = re.compile(r"^(\s*)(import|from)\s+(pypdfium2(?:_raw|_cfg)?)\b")


def rewrite(text: str) -> str:
    out = []
    for line in text.splitlines(keepends=True):
        match = IMPORT_LINE.match(line)
        if match:
            for old, new in RENAMES:
                if match.group(3) == old:
                    plain = re.fullmatch(rf"(\s*)import {old}(\s*)", line)
                    # "import pypdfium2_cfg" binds a name the module goes on to use
                    line = (f"{plain.group(1)}import {new} as {old}{plain.group(2)}"
                            if plain else line.replace(old, new, 1))
                    break
            # "from pypdfium2 import raw, internal" style lines may name more packages
            line = re.sub(r"\bpypdfium2_raw\b", "sailing_pdf._pdfium._raw", line)
        line = line.replace('logging.getLogger("pypdfium2")', 'logging.getLogger("sailing_pdf.engine")')
        out.append(line)
    return "".join(out)


def wheel_platform(site: Path) -> str:
    """The platform of the pypdfium2 wheel the bindings come from, e.g. linux_x64.

    Bindings are generated per platform, so a wheel may bundle the engine only for the
    platform recorded here (setup.py checks it).
    """
    dist = next(site.glob("pypdfium2-*.dist-info"))
    tags = [line.split(":", 1)[1].strip() for line in (dist / "WHEEL").read_text().splitlines()
            if line.startswith("Tag:")]
    tag = tags[0].rsplit("-", 1)[-1]
    system = ("windows" if tag.startswith("win") else "darwin" if tag.startswith("macosx")
              else "linux" if "linux" in tag else tag)
    cpu = next((cpu for suffix, cpu in (("x86_64", "x64"), ("amd64", "x64"), ("aarch64", "arm64"),
                                        ("arm64", "arm64")) if tag.endswith(suffix)), tag)
    return f"{system}_{cpu}"


def copy_tree(source: Path, target: Path, skip: tuple[str, ...] = ()) -> None:
    for path in sorted(source.rglob("*")):
        if "__pycache__" in path.parts or path.name in skip:
            continue
        relative = path.relative_to(source)
        if any(part in skip for part in relative.parts):
            continue
        destination = target / relative
        if path.is_dir():
            destination.mkdir(parents=True, exist_ok=True)
        elif path.suffix == ".py":
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(rewrite(path.read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
        elif path.suffix in (".json", ".txt", ".md", ".ijg"):
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, destination)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--from", dest="source", type=Path,
                        help="site-packages holding pypdfium2 (default: the installed one)")
    args = parser.parse_args()
    site = args.source
    if site is None:
        spec = importlib.util.find_spec("pypdfium2")
        if spec is None or spec.origin is None:
            raise SystemExit("pypdfium2 is not installed")
        site = Path(spec.origin).resolve().parent.parent
    version = json.loads((site / "pypdfium2_raw" / "version.json").read_text())
    if version["build"] != PDFIUM_BUILD:
        raise SystemExit(f"pypdfium2 is for PDFium {version['build']}, the engine is {PDFIUM_BUILD}")

    if TARGET.exists():
        keep = [p for p in TARGET.rglob(f"*{ENGINE_NAME}.*")]  # a staged engine binary
        saved = {p.relative_to(TARGET): p.read_bytes() for p in keep}
        shutil.rmtree(TARGET)
    else:
        saved = {}
    copy_tree(site / "pypdfium2", TARGET, skip=("__main__.py",))
    copy_tree(site / "pypdfium2_cfg", TARGET / "_cfg")
    copy_tree(site / "pypdfium2_raw", TARGET / "_raw", skip=("pdfium.dll", "libpdfium.so", "libpdfium.dylib"))

    bindings = TARGET / "_raw" / "bindings.py"
    text = bindings.read_text(encoding="utf-8")
    old = "    libpaths = ('./{prefix}{name}.{suffix}',),"
    if text.count(old) != 1:
        raise SystemExit("unexpected library loader in bindings.py")
    bindings.write_text(text.replace(old, f"    libpaths = ('./{{prefix}}{ENGINE_NAME}.{{suffix}}',),"),
                        encoding="utf-8", newline="\n")
    # The BSD workaround asked platform.system(), which queries WMI on Windows: tens of
    # milliseconds on every import. sys.platform answers the same question for free.
    init = TARGET / "_raw" / "__init__.py"
    text = init.read_text(encoding="utf-8")
    checks = (("import platform  #, sys\n", "import sys\n"),
              ('if platform.system().lower().endswith("bsd"):', 'if "bsd" in sys.platform:'))
    for old, new in checks:
        if text.count(old) != 1:
            raise SystemExit("unexpected platform check in _raw/__init__.py")
        text = text.replace(old, new)
    init.write_text(text, encoding="utf-8", newline="\n")
    version.update(origin="sailing", flags=["sailing-text-extraction"],
                   sailing_platform=wheel_platform(site))
    (TARGET / "_raw" / "version.json").write_text(json.dumps(version, indent=2) + "\n", encoding="utf-8")

    licenses = TARGET / "licenses"
    dist = next(site.glob("pypdfium2-*.dist-info"))
    for path in sorted((dist / "licenses").rglob("*")):
        if path.is_file():
            relative = path.relative_to(dist / "licenses")
            # BUILD_LICENSES of the platform build: PDFium and the libraries linked into it.
            parts = relative.parts
            if parts[0] == "data":
                relative = Path("pdfium", *parts[3:])
            else:
                relative = Path("pypdfium2", *parts[1:])
            (licenses / relative).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, licenses / relative)
    for relative, data in saved.items():
        (TARGET / relative).write_bytes(data)
    print("engine package written to", TARGET.relative_to(ROOT))


if __name__ == "__main__":
    main()
