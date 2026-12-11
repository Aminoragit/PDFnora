#!/bin/bash -eux
# Turn pdfium-binaries' staging output into the pdfnora engine: the library under its own
# name (so it never collides with another PDFium in the same process), its licenses, and
# facts the wheel build needs (minimum macOS, newest glibc symbol).
# usage: package-engine.sh OS CPU STAGING_DIR OUT_DIR
set -euxo pipefail
OS=$1
CPU=$2
STAGING=$3
OUT=$4

mkdir -p "$OUT/licenses"
case "$OS" in
  linux)
    LIB="$OUT/libpdfnora_pdfium.so"
    cp "$STAGING/lib/libpdfium.so" "$LIB"
    sudo apt-get update -qq
    sudo apt-get install -y -qq patchelf
    patchelf --set-soname libpdfnora_pdfium.so "$LIB"
    (objdump -T "$LIB" | grep -o 'GLIBC_[0-9.]*' | sort -uV | tail -1 > "$OUT/glibc.txt") || true
    ;;
  mac)
    LIB="$OUT/libpdfnora_pdfium.dylib"
    cp "$STAGING/lib/libpdfium.dylib" "$LIB"
    install_name_tool -id @rpath/libpdfnora_pdfium.dylib "$LIB"
    codesign --force --sign - "$LIB"
    otool -l "$LIB" | awk '/LC_BUILD_VERSION/ {found = 1} found && /minos/ {print $2; exit}' > "$OUT/minos.txt"
    test -s "$OUT/minos.txt"
    ;;
  win)
    LIB="$OUT/pdfnora_pdfium.dll"
    cp "$STAGING/bin/pdfium.dll" "$LIB"
    ;;
  *)
    echo "unsupported OS $OS" >&2
    exit 1
    ;;
esac

# Both repository patches must be present before bundling the engine.
grep -aqF FPDF_SetTextOnlyParsing "$LIB"
grep -aqF FPDF_NoraTextEditingVersion "$LIB"

cp -R "$STAGING/licenses/." "$OUT/licenses/"
cp "$STAGING/LICENSE" "$OUT/licenses/pdfium-binaries.txt"
cp "$STAGING/args.gn" "$OUT/args.gn"
echo "$OS-$CPU" > "$OUT/target.txt"
ls -la "$OUT" "$OUT/licenses"
