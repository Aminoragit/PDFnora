#!/bin/bash -eux
# Make the checkout ready to build wheels that bundle the pdfnora engine for one platform:
# bindings generated for that platform (from the matching pypdfium2 wheel), and the
# license texts of the engine build itself.
# usage: prepare-wheel.sh PYPDFIUM2_PLATFORM_TAG ENGINE_DIR ENGINE_FILE
set -euxo pipefail
PLATFORM=$1
ENGINE=$2
BINARY=$3

test -f "$ENGINE/$BINARY"
rm -rf pp
python -m pip download "pypdfium2==${PYPDFIUM2_VERSION:?}" --no-deps --only-binary=:all: \
  --platform "$PLATFORM" -d pp
python -m zipfile -e pp/pypdfium2-*.whl pp/site
python tools/vendor_pdfium.py --from pp/site
rm -rf pp

rm -rf pdfnora/_pdfium/licenses/pdfium
mkdir -p pdfnora/_pdfium/licenses/pdfium
cp -R "$ENGINE/licenses/." pdfnora/_pdfium/licenses/pdfium/
python - <<'EOF'
import json
print("bindings for", json.load(open("pdfnora/_pdfium/_raw/version.json"))["pdfnora_platform"])
EOF
