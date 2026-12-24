# -*- mode: python ; coding: utf-8 -*-
import importlib.util
import os
import sys
from PyInstaller.utils.hooks import collect_submodules

ROOT_DIR = os.path.abspath(os.path.join(SPECPATH, '..'))
SRC_DIR = os.path.join(ROOT_DIR, 'src')
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

block_cipher = None

estisketch_modules = collect_submodules('EstiSketch')
assert 'EstiSketch.main' in estisketch_modules, (
    f"Failed to collect EstiSketch submodules from {SRC_DIR}"
)

hiddenimports = [
    'gi',
    'gi.repository',
    'gi.repository.Gtk',
    'gi.repository.Gdk',
    'gi.repository.Gsk',
    'gi.repository.Graphene',
    'gi.repository.GdkPixbuf',
    'gi.repository.Gio',
    'gi.repository.GLib',
    'gi.repository.GObject',
    'gi.repository.Pango',
    'gi.repository.PangoCairo',
    'cairo',
    'numpy',
]
import glob

hiddenimports.extend(estisketch_modules)
if importlib.util.find_spec('reportlab') is not None:
    hiddenimports.extend(collect_submodules('reportlab'))
if importlib.util.find_spec('openpyxl') is not None:
    hiddenimports.extend(collect_submodules('openpyxl'))
if importlib.util.find_spec('et_xmlfile') is not None:
    hiddenimports.extend(collect_submodules('et_xmlfile'))

native_binaries = [
    (path, 'EstiSketch')
    for ext in ('_native_3d*.so', '_native_3d*.pyd', '_native_3d*.dylib')
    for path in glob.glob(os.path.join(SRC_DIR, 'EstiSketch', ext))
]

demo_house_datas = [
    (path, os.path.join('examples', 'demo_houses'))
    for ext in ('*.esk', '*.xml')
    for path in sorted(glob.glob(os.path.join(ROOT_DIR, 'examples', 'demo_houses', ext)))
]
assert demo_house_datas, (
    f"No demo_houses example files found in "
    f"{os.path.join(ROOT_DIR, 'examples', 'demo_houses')}"
)

a = Analysis(
    [os.path.join(ROOT_DIR, 'run_estisketch.py')],
    pathex=[SRC_DIR],
    binaries=native_binaries,
    datas=[
        (os.path.join(SRC_DIR, 'EstiSketch', 'Icons'), os.path.join('EstiSketch', 'Icons')),
        (os.path.join(SRC_DIR, 'EstiSketch', 'Resources'), os.path.join('EstiSketch', 'Resources')),
        (os.path.join(SRC_DIR, 'EstiSketch', 'assets_3d'), os.path.join('EstiSketch', 'assets_3d')),
        (os.path.join(SRC_DIR, 'EstiSketch', 'textures'), os.path.join('EstiSketch', 'textures')),
        (os.path.join(SRC_DIR, 'EstiSketch', 'settings.json'), 'EstiSketch'),
        (os.path.join(ROOT_DIR, 'RELEASE_NOTES.md'), '.'),
        *demo_house_datas,
    ],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={
        'gi': {
            'module-versions': {
                'Gtk': '4.0',
                'Gdk': '4.0',
                'Gsk': '4.0',
            },
        },
    },
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

# Host-coupled GPU/driver and core C/C++ runtime libraries must come from the host: bundling
# them breaks Mesa/DRI drivers and display connections on other distros. The Wayland client
# libraries are deliberately NOT listed here; build_pyinstaller_appimage.sh bundles them so the
# bundled newer libgtk-4 finds symbols such as wl_fixes_interface on older hosts.
HOST_COUPLED_LIB_PREFIXES = (
    'libGL.so', 'libEGL.so', 'libGLX.so', 'libGLdispatch.so', 'libOpenGL.so', 'libGLESv2.so',
    'libdrm.so', 'libgbm.so', 'libc.so', 'libm.so', 'libdl.so', 'libpthread.so', 'librt.so',
    'libresolv.so', 'ld-linux',
)
# System C++ runtime: excluded for apt-built GTK, but kept for conda-forge GTK because its
# libraries (ICU, etc.) need a newer GLIBCXX than Ubuntu 22.04's host libstdc++ provides.
if not os.environ.get('CONDA_PREFIX'):
    HOST_COUPLED_LIB_PREFIXES += ('libstdc++.so', 'libgcc_s.so')
a.binaries = [
    entry for entry in a.binaries
    if not os.path.basename(entry[0]).startswith(HOST_COUPLED_LIB_PREFIXES)
]

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='estisketch',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='estisketch',
)
