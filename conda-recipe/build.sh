#!/usr/bin/env bash
# POSIX (macOS/Linux) build script for EstiSketch conda package
set -euo pipefail

"$PYTHON" packaging/build_native_3d.py
"$PYTHON" -m pip install . --no-deps --no-build-isolation --ignore-installed -vv

mkdir -p "$PREFIX/Menu"
cp -f "menu/estisketch-menu.json" "$PREFIX/Menu/estisketch-menu.json"
cp -f "packaging/estisketch_128.png" "$PREFIX/Menu/estisketch.png"
"$PYTHON" "packaging/make_icns.py" \
    "$PREFIX/Menu/estisketch.icns" \
    "src/EstiSketch/Icons/estisketch.png" \
    "packaging/estisketch_128.png"

mkdir -p "$PREFIX/share/estisketch/examples/demo_houses"
cp -f "RELEASE_NOTES.md" "$PREFIX/share/estisketch/RELEASE_NOTES.md"

shopt -s nullglob
demo_files=(examples/demo_houses/*.esk examples/demo_houses/*.xml)
if [ "${#demo_files[@]}" -eq 0 ]; then
    echo "Error: No .esk or .xml files found in examples/demo_houses" >&2
    exit 1
fi
cp -f "${demo_files[@]}" "$PREFIX/share/estisketch/examples/demo_houses/"
