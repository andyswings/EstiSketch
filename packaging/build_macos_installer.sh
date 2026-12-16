#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

pushd "$PROJECT_ROOT" >/dev/null
cleanup() {
    popd >/dev/null || true
}
trap cleanup EXIT

TMP_BASE="${TMPDIR:-/tmp}"
TMP_BASE="${TMP_BASE%/}"
BUILD_ROOT="$TMP_BASE/es-mac-bld"
STAGE_SRC="$BUILD_ROOT/src"
# Keep conda-build output in a sibling path that does not share $STAGE_SRC as a string prefix.
export CONDA_BLD_PATH="$BUILD_ROOT/cb"
export CONDA_REPORT_ERRORS="false"
CTOR_DIR="$BUILD_ROOT/ctor"
DIST_DIR="$PROJECT_ROOT/dist"

rm -rf "$BUILD_ROOT"
mkdir -p "$STAGE_SRC" "$CONDA_BLD_PATH" "$CTOR_DIR" "$DIST_DIR"

echo "Staging clean source tree into $STAGE_SRC..."
for f in pyproject.toml setup.py LICENSE.txt README.md RELEASE_NOTES.md; do
    if [ -f "$PROJECT_ROOT/$f" ]; then
        cp -f "$PROJECT_ROOT/$f" "$STAGE_SRC/$f"
    fi
done

for d in src menu packaging conda-recipe; do
    if [ -d "$PROJECT_ROOT/$d" ]; then
        cp -R "$PROJECT_ROOT/$d" "$STAGE_SRC/$d"
    fi
done

DEMO_HOUSES_SRC="$PROJECT_ROOT/examples/demo_houses"
if [ ! -d "$DEMO_HOUSES_SRC" ]; then
    echo "Missing demo_houses examples directory: $DEMO_HOUSES_SRC" >&2
    exit 1
fi

shopt -s nullglob
DEMO_FILES=("$DEMO_HOUSES_SRC"/*.esk "$DEMO_HOUSES_SRC"/*.xml)
if [ "${#DEMO_FILES[@]}" -eq 0 ]; then
    echo "No .esk or .xml example files found in $DEMO_HOUSES_SRC" >&2
    exit 1
fi
DEMO_HOUSES_STAGE="$STAGE_SRC/examples/demo_houses"
mkdir -p "$DEMO_HOUSES_STAGE"
cp -f "${DEMO_FILES[@]}" "$DEMO_HOUSES_STAGE/"

RUST_STAGE="$STAGE_SRC/rust"
mkdir -p "$RUST_STAGE"
for rf in Cargo.toml Cargo.lock; do
    if [ -f "$PROJECT_ROOT/rust/$rf" ]; then
        cp -f "$PROJECT_ROOT/rust/$rf" "$RUST_STAGE/$rf"
    fi
done
if [ -d "$PROJECT_ROOT/rust/crates" ]; then
    cp -R "$PROJECT_ROOT/rust/crates" "$RUST_STAGE/crates"
fi

find "$STAGE_SRC" -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
find "$STAGE_SRC" -type f \( -name "*.pyc" -o -name "*.pyo" -o -name "*.pyd" -o -name "_native_3d*.so" -o -name "_native_3d*.dylib" \) -delete 2>/dev/null || true

# Ensure Conda base bin/ (where constructor and python3 live) is on PATH even in non-login shells.
if command -v conda >/dev/null 2>&1; then
    CONDA_BASE="$(conda info --base 2>/dev/null || true)"
    if [ -n "$CONDA_BASE" ] && [ -d "$CONDA_BASE/bin" ]; then
        case ":$PATH:" in
            *":$CONDA_BASE/bin:"*) ;;
            *) export PATH="$CONDA_BASE/bin:$PATH" ;;
        esac
    fi
fi

echo "Building EstiSketch conda package into $CONDA_BLD_PATH..."
conda build "$STAGE_SRC/conda-recipe" --python 3.12 --no-anaconda-upload --override-channels -c conda-forge

CHANNEL_URI="$(python3 -c 'from pathlib import Path; import sys; print(Path(sys.argv[1]).resolve().as_uri())' "$CONDA_BLD_PATH")"
echo "Staging Constructor config with local channel $CHANNEL_URI..."
cp -f "$PROJECT_ROOT/LICENSE.txt" "$CTOR_DIR/LICENSE.txt"
python3 -c '
from pathlib import Path
import sys

src = Path(sys.argv[1]).read_text(encoding="utf-8")
dst = Path(sys.argv[2])
dst.write_text(src.replace("../estisketch-conda-bld", sys.argv[3]), encoding="utf-8")
' "$PROJECT_ROOT/construct.yaml" "$CTOR_DIR/construct.yaml" "$CHANNEL_URI"

echo "Building macOS installer (.pkg) into $DIST_DIR..."
constructor "$CTOR_DIR" --output-dir "$DIST_DIR"

shopt -s nullglob
PKGS=("$DIST_DIR"/*.pkg)
if [ "${#PKGS[@]}" -eq 0 ]; then
    echo "Error: No .pkg installer created in $DIST_DIR" >&2
    exit 1
fi

for pkg in "${PKGS[@]}"; do
    PKG_EXPANDED="$BUILD_ROOT/pkg_expanded"
    rm -rf "$PKG_EXPANDED"
    echo "Patching macOS pkg preinstall for in-place upgrade replacement: $pkg"
    APP_VERSION="$(python3 -c '
import importlib.util, sys
from pathlib import Path
spec = importlib.util.spec_from_file_location("qa_packaging", Path("packaging/qa_packaging.py"))
mod = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = mod
spec.loader.exec_module(mod)
print(mod.read_version_py(Path(".")))
')"
    pkgutil --expand-full "$pkg" "$PKG_EXPANDED"
    python3 "$PROJECT_ROOT/packaging/patch_constructor_upgrade.py" --patch-macos-pkg-dir "$PKG_EXPANDED" --app-version "$APP_VERSION"
    pkgutil --flatten-full "$PKG_EXPANDED" "${pkg}.tmp"
    mv -f "${pkg}.tmp" "$pkg"
done

echo "macOS installer build complete:"
for pkg in "${PKGS[@]}"; do
    ls -lh "$pkg"
done
