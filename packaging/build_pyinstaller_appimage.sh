#!/bin/bash
set -e

# Build script for creating EstiSketch Fat AppImage using PyInstaller

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"
BUILD_DIR="$PROJECT_ROOT/build_pyinstaller"
APPDIR="$BUILD_DIR/EstiSketch.AppDir"
DIST_DIR="$PROJECT_ROOT/dist"

VERSION="$(python3 -c '
import ast, pathlib, re, sys
t = (pathlib.Path(sys.argv[1]) / "src/EstiSketch/version.py").read_text(encoding="utf-8")
m = re.search(r"^__version__\s*=\s*(.+)$", t, re.M)
if not m:
    raise SystemExit("ERROR: Could not find __version__ in src/EstiSketch/version.py")
print(ast.literal_eval(m.group(1)))
' "$PROJECT_ROOT")"
GITHUB_REPO="$(python3 -c '
import ast, pathlib, re, sys
t = (pathlib.Path(sys.argv[1]) / "src/EstiSketch/version.py").read_text(encoding="utf-8")
m = re.search(r"^GITHUB_REPO\s*=\s*(.+)$", t, re.M)
if not m:
    raise SystemExit("ERROR: Could not find GITHUB_REPO in src/EstiSketch/version.py")
print(ast.literal_eval(m.group(1)))
' "$PROJECT_ROOT")"
APPIMAGE_ARCH="x86_64"
GITHUB_OWNER="${GITHUB_REPO%%/*}"
GITHUB_REPO_NAME="${GITHUB_REPO#*/}"
GITHUB_URL="https://github.com/${GITHUB_REPO}"
OUTPUT_APPIMAGE="$DIST_DIR/EstiSketch-${VERSION}-${APPIMAGE_ARCH}.AppImage"
OUTPUT_ZSYNC="${OUTPUT_APPIMAGE}.zsync"
UPDATE_INFO="gh-releases-zsync|${GITHUB_OWNER}|${GITHUB_REPO_NAME}|latest|EstiSketch-*-${APPIMAGE_ARCH}.AppImage.zsync"

echo "Building EstiSketch ${VERSION} Fat AppImage with PyInstaller..."
echo "This will bundle Python + GTK4 + all dependencies"
echo ""

# Clean previous PyInstaller build artifacts (preserve other artifacts in dist/)
rm -rf "$BUILD_DIR" "$PROJECT_ROOT/build" "$DIST_DIR/estisketch"
mkdir -p "$APPDIR" "$DIST_DIR"

echo "Step 0/4: Building native 3D Rust extension..."
cd "$PROJECT_ROOT"
python3 "$SCRIPT_DIR/build_native_3d.py"

echo "Step 1/4: Running PyInstaller..."
pyinstaller --clean --noconfirm "$SCRIPT_DIR/estisketch.spec"

echo "Step 2/4: Copying PyInstaller output to AppDir..."
# PyInstaller creates dist/estisketch/ directory with executable and _internal/
mkdir -p "$APPDIR/usr/bin"
cp -r "$DIST_DIR/estisketch" "$APPDIR/usr/bin/"

# Bundle Wayland client libraries next to libgtk-4.so.1. The bundled GTK may be built against a
# newer Wayland than older hosts ship (wl_fixes_interface needs Wayland >= 1.24). Copy each real
# file and recreate its soname symlink so the dynamic loader resolves the bundled copy.
INTERNAL_DIR="$APPDIR/usr/bin/estisketch/_internal"
bundle_wayland_lib() {
    local soname="$1" resolved real
    resolved=""
    # Prefer the conda env that built libgtk-4 so the Wayland ABI matches the bundled GTK.
    if [ -n "${CONDA_PREFIX:-}" ] && [ -e "$CONDA_PREFIX/lib/$soname" ]; then
        resolved="$CONDA_PREFIX/lib/$soname"
    else
        resolved="$(ldconfig -p | awk -v s="$soname" '$1 == s && /x86-64/ {print $NF; exit}')"
    fi
    if [ -z "$resolved" ]; then
        echo "ERROR: $soname not found on build host (install libwayland-dev/libwayland-client0)" >&2
        exit 1
    fi
    real="$(readlink -f "$resolved")"
    rm -f "$INTERNAL_DIR/$soname"
    cp -f "$real" "$INTERNAL_DIR/$(basename "$real")"
    if [ "$(basename "$real")" != "$soname" ]; then
        ln -sf "$(basename "$real")" "$INTERNAL_DIR/$soname"
    fi
}
for lib in libwayland-client.so.0 libwayland-cursor.so.0 libwayland-egl.so.1; do
    bundle_wayland_lib "$lib"
done

# libtiff (bundled from conda) needs libjpeg-turbo 3.x symbols such as jpeg12_write_raw_data.
# PyInstaller can resolve libjpeg.so.8 to the older host copy (e.g. Ubuntu 22.04's 2.1.x), which
# makes importing Gtk fail, so force the conda copy that libtiff was built against.
if [ -n "${CONDA_PREFIX:-}" ] && [ -e "$CONDA_PREFIX/lib/libjpeg.so.8" ]; then
    bundle_wayland_lib libjpeg.so.8
    if ! nm -D "$INTERNAL_DIR/libjpeg.so.8" | grep -q jpeg12_write_raw_data; then
        echo "ERROR: bundled libjpeg.so.8 lacks jpeg12_write_raw_data required by libtiff" >&2
        exit 1
    fi
fi

# Create proper directory structure
mkdir -p "$APPDIR/usr/share/applications"
mkdir -p "$APPDIR/usr/share/estisketch/examples/demo_houses"
mkdir -p "$APPDIR/usr/share/icons/hicolor/128x128/apps"

shopt -s nullglob
DEMO_SAMPLE_FILES=("$PROJECT_ROOT/examples/demo_houses"/*.esk "$PROJECT_ROOT/examples/demo_houses"/*.xml)
if [ "${#DEMO_SAMPLE_FILES[@]}" -eq 0 ]; then
    echo "ERROR: No .esk or .xml example files found in $PROJECT_ROOT/examples/demo_houses" >&2
    exit 1
fi
cp -f "${DEMO_SAMPLE_FILES[@]}" "$APPDIR/usr/share/estisketch/examples/demo_houses/"
shopt -u nullglob

# Bundle a fallback Fontconfig tree (dereferencing symlinks) so conda-built
# libfontconfig works even when host /etc/fonts/fonts.conf is absent.
FONTCONFIG_SRC=""
if [ -n "${CONDA_PREFIX:-}" ] && [ -f "$CONDA_PREFIX/etc/fonts/fonts.conf" ]; then
    FONTCONFIG_SRC="$CONDA_PREFIX/etc/fonts"
elif [ -f /etc/fonts/fonts.conf ]; then
    FONTCONFIG_SRC="/etc/fonts"
fi
if [ -n "$FONTCONFIG_SRC" ]; then
    mkdir -p "$APPDIR/etc/fonts"
    cp -rL "$FONTCONFIG_SRC/." "$APPDIR/etc/fonts/"
fi

# Bundle a fallback xkeyboard-config tree (dereferencing symlinks) so conda-built
# libxkbcommon works even when host XKB data is absent or in a non-standard path.
XKB_SRC=""
for _xkb_candidate in \
    "${CONDA_PREFIX:+$CONDA_PREFIX/share/xkeyboard-config-2}" \
    "${CONDA_PREFIX:+$CONDA_PREFIX/share/X11/xkb}" \
    "/usr/share/xkeyboard-config-2" \
    "/usr/share/X11/xkb"; do
    if [ -n "$_xkb_candidate" ] && [ -f "$_xkb_candidate/rules/evdev" ]; then
        XKB_SRC="$_xkb_candidate"
        break
    fi
done
if [ -z "$XKB_SRC" ]; then
    echo "ERROR: Could not locate xkeyboard-config rules/evdev to bundle into AppImage" >&2
    exit 1
fi
mkdir -p "$APPDIR/usr/share/X11/xkb"
cp -rL "$XKB_SRC/." "$APPDIR/usr/share/X11/xkb/"

# Copy desktop file (injecting AppImage update metadata at build time) and icon
DESKTOP_DEST="$APPDIR/usr/share/applications/estisketch.desktop"
cp "$SCRIPT_DIR/estisketch.desktop" "$DESKTOP_DEST"
[ -n "$(tail -c 1 "$DESKTOP_DEST")" ] && printf '\n' >> "$DESKTOP_DEST"
cat >> "$DESKTOP_DEST" << EOF
X-AppImage-Homepage=${GITHUB_URL}
X-AppImage-Name=EstiSketch
X-AppImage-Version=${VERSION}
X-AppImage-Arch=${APPIMAGE_ARCH}
X-AppImage-UpdateURL=${GITHUB_URL}
EOF
cp "$SCRIPT_DIR/estisketch_128.png" "$APPDIR/usr/share/icons/hicolor/128x128/apps/estisketch.png"

# Create symlinks for AppImage (required by AppImage spec)
ln -s usr/share/applications/estisketch.desktop "$APPDIR/estisketch.desktop"
ln -s usr/share/icons/hicolor/128x128/apps/estisketch.png "$APPDIR/estisketch.png"

echo "Step 3/4: Creating AppRun launcher..."
cat > "$APPDIR/AppRun" << 'EOF'
#!/bin/bash
HERE="$(dirname "$(readlink -f "${0}")")"

# Bundled libs (incl. Wayland) must precede host paths such as /usr/lib/x86_64-linux-gnu
export LD_LIBRARY_PATH="$HERE/usr/bin/estisketch/_internal:$HERE/usr/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"

# Set up data directories
export XDG_DATA_DIRS="$HERE/usr/share:${XDG_DATA_DIRS:-/usr/local/share:/usr/share}"

# Conda-built libfontconfig hardcodes its build-time prefix for fonts.conf;
# point it at the host system fontconfig (or bundled fallback) when unset.
if [ -z "${FONTCONFIG_FILE:-}" ]; then
    if [ -f /etc/fonts/fonts.conf ]; then
        export FONTCONFIG_FILE=/etc/fonts/fonts.conf
    elif [ -f "$HERE/etc/fonts/fonts.conf" ]; then
        export FONTCONFIG_FILE="$HERE/etc/fonts/fonts.conf"
    fi
fi
if [ -z "${FONTCONFIG_PATH:-}" ]; then
    if [ -d /etc/fonts ]; then
        export FONTCONFIG_PATH=/etc/fonts
    elif [ -d "$HERE/etc/fonts" ]; then
        export FONTCONFIG_PATH="$HERE/etc/fonts"
    fi
fi

# Conda-built libxkbcommon hardcodes its build-time prefix for xkeyboard-config;
# point it at the host XKB data (or bundled fallback) when unset.
if [ -z "${XKB_CONFIG_ROOT:-}" ]; then
    if [ -f /usr/share/X11/xkb/rules/evdev ]; then
        export XKB_CONFIG_ROOT=/usr/share/X11/xkb
    elif [ -f /usr/share/xkeyboard-config-2/rules/evdev ]; then
        export XKB_CONFIG_ROOT=/usr/share/xkeyboard-config-2
    elif [ -f "$HERE/usr/share/X11/xkb/rules/evdev" ]; then
        export XKB_CONFIG_ROOT="$HERE/usr/share/X11/xkb"
    fi
fi

# GTK 4.16-4.20 EGL/Vulkan renderers can produce transparent windows on VirtualBox
# / VMware virtualized GPUs when DRI2 fails authentication; fall back to Cairo.
if [ -z "${GSK_RENDERER:-}" ]; then
    _use_cairo_gsk=0
    case "${LIBGL_ALWAYS_SOFTWARE:-}" in
        1|true|TRUE) _use_cairo_gsk=1 ;;
    esac
    if [ "$_use_cairo_gsk" -eq 0 ]; then
        for _dmi_file in /sys/class/dmi/id/product_name /sys/class/dmi/id/sys_vendor /sys/class/dmi/id/board_vendor; do
            if [ -r "$_dmi_file" ] && grep -qiE "virtualbox|innotek|vmware|qemu|bochs|parallels|virtual machine|kvm" "$_dmi_file" 2>/dev/null; then
                _use_cairo_gsk=1
                break
            fi
        done
    fi
    if [ "$_use_cairo_gsk" -eq 0 ]; then
        for _pci_vendor in /sys/bus/pci/devices/*/vendor; do
            if [ -r "$_pci_vendor" ] && grep -qiE "^0x(80ee|15ad)$" "$_pci_vendor" 2>/dev/null; then
                _use_cairo_gsk=1
                break
            fi
        done
    fi
    if [ "$_use_cairo_gsk" -eq 1 ]; then
        export GSK_RENDERER=cairo
    fi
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
APPIMAGETOOL="$BUILD_DIR/appimagetool-x86_64.AppImage"
if [ ! -f "$APPIMAGETOOL" ]; then
    echo "Downloading appimagetool..."
    wget -q -O "$APPIMAGETOOL" "https://github.com/AppImage/AppImageKit/releases/download/continuous/appimagetool-x86_64.AppImage"
    chmod +x "$APPIMAGETOOL"
fi

# Build AppImage from DIST_DIR because appimagetool writes the .zsync file to $PWD.
# Unset VERSION so appimagetool does not replace the root desktop symlink with a duplicate file.
# extract-and-run works in containers/CI without FUSE.
cd "$DIST_DIR"
rm -f "$OUTPUT_APPIMAGE" "$OUTPUT_ZSYNC"
env -u VERSION APPIMAGE_EXTRACT_AND_RUN=1 ARCH="$APPIMAGE_ARCH" "$APPIMAGETOOL" \
    -u "$UPDATE_INFO" \
    "$APPDIR" "$(basename "$OUTPUT_APPIMAGE")"

if [ ! -f "$OUTPUT_ZSYNC" ]; then
    echo "ERROR: Expected zsync file was not generated: $OUTPUT_ZSYNC" >&2
    exit 1
fi

echo ""
echo "✓ Fat AppImage created successfully!"
echo "Location: $OUTPUT_APPIMAGE"
echo "Zsync: $OUTPUT_ZSYNC"
SIZE=$(du -h "$OUTPUT_APPIMAGE" | cut -f1)
echo "Size: $SIZE"
echo ""
echo "To run: $OUTPUT_APPIMAGE"
echo ""
echo "This AppImage includes Python and all dependencies!"
