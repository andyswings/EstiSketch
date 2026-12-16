#!/bin/bash
set -euo pipefail

# Build script for creating a portable EstiSketch Fat AppImage using PyInstaller
# inside a conda-forge environment pinned to sysroot_linux-64=2.28 (glibc <= 2.28).

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"
BUILD_DIR="$PROJECT_ROOT/build_pyinstaller"
APPDIR="$BUILD_DIR/EstiSketch.AppDir"
DIST_DIR="$PROJECT_ROOT/dist"
CONDA_ENV_DIR="$BUILD_DIR/conda_env"
TOOLS_DIR="$BUILD_DIR/tools"
CARGO_TARGET_DIR_APPIMAGE="$BUILD_DIR/cargo_target"

VERSION="$(python3 -c "import ast, pathlib, re; t = (pathlib.Path('$PROJECT_ROOT') / 'src/EstiSketch/version.py').read_text(); m = re.search(r'^__version__\s*=\s*(.+)$', t, re.M); print(ast.literal_eval(m.group(1)))")"
OUTPUT_APPIMAGE="$DIST_DIR/EstiSketch-${VERSION}-x86_64.AppImage"

echo "Building EstiSketch ${VERSION} Fat AppImage with PyInstaller..."
echo "This will bundle Python + GTK4 + all dependencies"
echo ""

# Clean previous PyInstaller output directories while preserving cached build tools/env
rm -rf "$APPDIR" "$PROJECT_ROOT/build" "$DIST_DIR/estisketch"
mkdir -p "$BUILD_DIR" "$APPDIR" "$DIST_DIR" "$TOOLS_DIR"

CONDA_PKGS=(
    "python=3.12"
    "gtk4>=4.20.3"
    "pygobject>=3.54.5"
    "gobject-introspection>=1.84.0"
    "cairo>=1.18.4"
    "pycairo"
    "numpy>=1.26,<3"
    "reportlab"
    "cryptography"
    "adwaita-icon-theme"
    "hicolor-icon-theme"
    "gsettings-desktop-schemas"
    "librsvg"
    "gdk-pixbuf"
    "pyinstaller"
    "gcc_linux-64"
    "sysroot_linux-64=2.28"
    "pkg-config"
    "pip"
    "setuptools>=61.0"
)

download_file() {
    local url="$1"
    local dest="$2"
    if command -v curl >/dev/null 2>&1; then
        curl -fsSL -o "$dest" "$url"
    elif command -v wget >/dev/null 2>&1; then
        wget -q -O "$dest" "$url"
    else
        echo "Error: neither curl nor wget is available to download $url" >&2
        exit 1
    fi
}

ensure_micromamba() {
    if command -v micromamba >/dev/null 2>&1; then
        command -v micromamba
        return
    fi
    local mm_bin="$TOOLS_DIR/micromamba"
    if [ ! -x "$mm_bin" ]; then
        echo "Downloading standalone micromamba into $mm_bin..." >&2
        local mm_url="https://micro.mamba.pm/api/micromamba/linux-64/latest"
        if command -v curl >/dev/null 2>&1; then
            curl -fsSL "$mm_url" | tar -xj -C "$TOOLS_DIR" --strip-components=1 bin/micromamba
        elif command -v wget >/dev/null 2>&1; then
            wget -qO- "$mm_url" | tar -xj -C "$TOOLS_DIR" --strip-components=1 bin/micromamba
        else
            echo "Error: neither curl nor wget is available to download micromamba" >&2
            exit 1
        fi
        chmod +x "$mm_bin"
    fi
    echo "$mm_bin"
}

ENV_PREFIX=""
if [ "${ESTISKETCH_APPIMAGE_USE_SYSTEM:-0}" = "1" ]; then
    echo "WARNING: ESTISKETCH_APPIMAGE_USE_SYSTEM=1 set; resulting AppImage will require host GLIBC!" >&2
    PYTHON_BIN="$(command -v python3)"
    PYINSTALLER_BIN="$(command -v pyinstaller)"
else
    if [ -n "${ESTISKETCH_APPIMAGE_CONDA_PREFIX:-}" ] && [ -d "${ESTISKETCH_APPIMAGE_CONDA_PREFIX}" ]; then
        ENV_PREFIX="$ESTISKETCH_APPIMAGE_CONDA_PREFIX"
    elif [ -n "${CONDA_PREFIX:-}" ] && [ -x "${CONDA_PREFIX}/bin/pyinstaller" ] && [ -x "${CONDA_PREFIX}/bin/x86_64-conda-linux-gnu-cc" ]; then
        ENV_PREFIX="$CONDA_PREFIX"
    else
        MICROMAMBA_BIN="$(ensure_micromamba)"
        if [ ! -x "$CONDA_ENV_DIR/bin/pyinstaller" ] || [ ! -x "$CONDA_ENV_DIR/bin/x86_64-conda-linux-gnu-cc" ]; then
            rm -rf "$CONDA_ENV_DIR"
            echo "Creating portable conda-forge AppImage build environment (sysroot_linux-64=2.28)..."
            "$MICROMAMBA_BIN" create -y -p "$CONDA_ENV_DIR" -c conda-forge --override-channels "${CONDA_PKGS[@]}"
        else
            echo "Reusing existing conda-forge AppImage build environment: $CONDA_ENV_DIR"
        fi
        ENV_PREFIX="$CONDA_ENV_DIR"
    fi

    echo "Using portable conda-forge prefix: $ENV_PREFIX"
    "$ENV_PREFIX/bin/pip" install --no-deps --no-build-isolation "$PROJECT_ROOT"
    PYTHON_BIN="$ENV_PREFIX/bin/python"
    PYINSTALLER_BIN="$ENV_PREFIX/bin/pyinstaller"
fi

echo "Step 0/4: Building native 3D Rust extension..."
cd "$PROJECT_ROOT"
if [ -n "$ENV_PREFIX" ]; then
    export CARGO_TARGET_DIR="$CARGO_TARGET_DIR_APPIMAGE"
    export PYO3_PYTHON="$PYTHON_BIN"
    export PYO3_USE_ABI3_FORWARD_COMPATIBILITY="1"
    export CC_x86_64_unknown_linux_gnu="$ENV_PREFIX/bin/x86_64-conda-linux-gnu-cc"
    export AR_x86_64_unknown_linux_gnu="$ENV_PREFIX/bin/x86_64-conda-linux-gnu-ar"
    export CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_LINKER="$ENV_PREFIX/bin/x86_64-conda-linux-gnu-cc"
fi
"$PYTHON_BIN" "$SCRIPT_DIR/build_native_3d.py"

echo "Step 1/4: Running PyInstaller..."
if [ -n "$ENV_PREFIX" ]; then
    export PATH="$ENV_PREFIX/bin:$PATH"
    export LD_LIBRARY_PATH="$ENV_PREFIX/lib"
    export PKG_CONFIG_LIBDIR="$ENV_PREFIX/lib/pkgconfig:$ENV_PREFIX/share/pkgconfig"
    export PKG_CONFIG_PATH="$ENV_PREFIX/lib/pkgconfig:$ENV_PREFIX/share/pkgconfig"
    export GI_TYPELIB_PATH="$ENV_PREFIX/lib/girepository-1.0"
    export XDG_DATA_DIRS="$ENV_PREFIX/share"
    export GSETTINGS_SCHEMA_DIR="$ENV_PREFIX/share/glib-2.0/schemas"
    export GIO_MODULE_DIR="$ENV_PREFIX/lib/gio/modules"
    if [ -f "$ENV_PREFIX/lib/gdk-pixbuf-2.0/2.10.0/loaders.cache" ]; then
        export GDK_PIXBUF_MODULE_FILE="$ENV_PREFIX/lib/gdk-pixbuf-2.0/2.10.0/loaders.cache"
        export GDK_PIXBUF_MODULEDIR="$ENV_PREFIX/lib/gdk-pixbuf-2.0/2.10.0/loaders"
    fi
fi
"$PYINSTALLER_BIN" --clean --noconfirm "$SCRIPT_DIR/estisketch.spec"

echo "Step 2/4: Copying PyInstaller output to AppDir..."
# PyInstaller creates dist/estisketch/ directory with executable and _internal/
mkdir -p "$APPDIR/usr/bin"
cp -r "$DIST_DIR/estisketch" "$APPDIR/usr/bin/"

# Create proper directory structure
mkdir -p "$APPDIR/usr/share/applications"
mkdir -p "$APPDIR/usr/share/icons/hicolor/128x128/apps"

# Copy desktop file and icon
cp "$SCRIPT_DIR/estisketch.desktop" "$APPDIR/usr/share/applications/"
cp "$SCRIPT_DIR/estisketch_128.png" "$APPDIR/usr/share/icons/hicolor/128x128/apps/estisketch.png"

# Create symlinks for AppImage (required by AppImage spec)
ln -s usr/share/applications/estisketch.desktop "$APPDIR/estisketch.desktop"
ln -s usr/share/icons/hicolor/128x128/apps/estisketch.png "$APPDIR/estisketch.png"

echo "Step 3/4: Creating AppRun launcher..."
cat > "$APPDIR/AppRun" << 'EOF'
#!/bin/bash
HERE="$(dirname "$(readlink -f "${0}")")"

# Set up library paths without introducing an empty trailing path component
if [ -d "$HERE/usr/lib" ]; then
    export LD_LIBRARY_PATH="$HERE/usr/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
fi

# Set up data directories (include bundled _internal/share if present)
EXTRA_XDG_DATA="$HERE/usr/share"
if [ -d "$HERE/usr/bin/estisketch/_internal/share" ]; then
    EXTRA_XDG_DATA="$EXTRA_XDG_DATA:$HERE/usr/bin/estisketch/_internal/share"
fi
export XDG_DATA_DIRS="$EXTRA_XDG_DATA:${XDG_DATA_DIRS:-/usr/local/share:/usr/share}"

# Ensure bundled fontconfig resolves host system font configuration
if [ -z "${FONTCONFIG_FILE:-}" ] && [ -f /etc/fonts/fonts.conf ]; then
    export FONTCONFIG_FILE="/etc/fonts/fonts.conf"
fi
if [ -z "${FONTCONFIG_PATH:-}" ] && [ -d /etc/fonts ]; then
    export FONTCONFIG_PATH="/etc/fonts"
fi

# Run the PyInstaller executable
if [ -f "$HERE/usr/bin/estisketch/estisketch" ]; then
    exec "$HERE/usr/bin/estisketch/estisketch" "$@"
elif [ -f "$HERE/usr/estisketch" ]; then
    exec "$HERE/usr/estisketch" "$@"
else
    echo "Error: Could not find estisketch executable"
    exit 1
fi
EOF
chmod +x "$APPDIR/AppRun"

echo "Step 4/4: Building AppImage..."
# Download appimagetool if not present
APPIMAGETOOL="$TOOLS_DIR/appimagetool-x86_64.AppImage"
if [ ! -f "$APPIMAGETOOL" ]; then
    echo "Downloading appimagetool..."
    download_file "https://github.com/AppImage/AppImageKit/releases/download/continuous/appimagetool-x86_64.AppImage" "$APPIMAGETOOL"
    chmod +x "$APPIMAGETOOL"
fi

# Build AppImage (extract-and-run works in containers/CI without FUSE)
cd "$BUILD_DIR"
APPIMAGE_EXTRACT_AND_RUN=1 ARCH=x86_64 "$APPIMAGETOOL" "$APPDIR" "$OUTPUT_APPIMAGE"

echo ""
echo "✓ Fat AppImage created successfully!"
echo "Location: $OUTPUT_APPIMAGE"
SIZE=$(du -h "$OUTPUT_APPIMAGE" | cut -f1)
echo "Size: $SIZE"
echo ""
echo "To run: $OUTPUT_APPIMAGE"
echo ""
echo "This AppImage includes Python and all dependencies!"
