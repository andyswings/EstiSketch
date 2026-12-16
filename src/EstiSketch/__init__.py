import os
import sys

from .licensing import is_pro_licensed
from .version import __version__

__all__ = ["__version__", "is_pro_licensed"]

_WINDOWS_DLL_DIR_HANDLES = []


def _prepend_env_path(var_name: str, path: str) -> None:
    """Prepend ``path`` to an environment path variable if not already present."""
    existing = os.environ.get(var_name, "")
    parts = [p for p in existing.split(os.pathsep) if p] if existing else []
    norm_target = os.path.normcase(os.path.normpath(path))
    if any(os.path.normcase(os.path.normpath(p)) == norm_target for p in parts):
        return
    os.environ[var_name] = os.pathsep.join([path, *parts]) if parts else path


def _configure_windows_gtk_runtime() -> None:
    """Ensure Conda GTK4 DLLs, GI typelibs, and XDG data dirs are discoverable on Windows."""
    if sys.platform != "win32":
        return

    lib_dir = os.path.join(sys.prefix, "Library")
    lib_bin = os.path.join(lib_dir, "bin")
    if os.path.isdir(lib_bin):
        _prepend_env_path("PATH", lib_bin)
        add_dll_directory = getattr(os, "add_dll_directory", None)
        if add_dll_directory is not None:
            try:
                _WINDOWS_DLL_DIR_HANDLES.append(add_dll_directory(lib_bin))
            except OSError:
                pass

    typelib_dir = os.path.join(lib_dir, "lib", "girepository-1.0")
    if os.path.isdir(typelib_dir):
        _prepend_env_path("GI_TYPELIB_PATH", typelib_dir)

    share_dir = os.path.join(lib_dir, "share")
    if os.path.isdir(share_dir):
        _prepend_env_path("XDG_DATA_DIRS", share_dir)


def _configure_macos_gtk_runtime() -> None:
    """Ensure Conda GTK4 GI typelibs, XDG data dirs, and GSettings schemas work on macOS."""
    if sys.platform != "darwin":
        return

    typelib_dir = os.path.join(sys.prefix, "lib", "girepository-1.0")
    if os.path.isdir(typelib_dir):
        _prepend_env_path("GI_TYPELIB_PATH", typelib_dir)

    share_dir = os.path.join(sys.prefix, "share")
    if os.path.isdir(share_dir):
        _prepend_env_path("XDG_DATA_DIRS", share_dir)

    schemas_dir = os.path.join(sys.prefix, "share", "glib-2.0", "schemas")
    if os.path.isdir(schemas_dir) and "GSETTINGS_SCHEMA_DIR" not in os.environ:
        os.environ["GSETTINGS_SCHEMA_DIR"] = schemas_dir


_VM_DMI_MARKERS: tuple[str, ...] = (
    "virtualbox",
    "innotek",
    "vmware",
    "qemu",
    "bochs",
    "parallels",
    "virtual machine",
    "kvm",
)

_VM_PCI_VENDORS: frozenset[str] = frozenset({"0x80ee", "0x15ad"})


def _is_linux_virtualized_gpu(
    dmi_dir: str = "/sys/class/dmi/id",
    pci_dir: str = "/sys/bus/pci/devices",
) -> bool:
    """Return True when running inside a Linux VM or forced software-GL session."""
    if os.environ.get("LIBGL_ALWAYS_SOFTWARE", "").strip().lower() in ("1", "true"):
        return True

    for dmi_file in ("product_name", "sys_vendor", "board_vendor"):
        path = os.path.join(dmi_dir, dmi_file)
        try:
            with open(path, encoding="utf-8", errors="ignore") as fh:
                val = fh.read().strip().lower()
        except OSError:
            continue
        if any(marker in val for marker in _VM_DMI_MARKERS):
            return True

    try:
        entries = os.listdir(pci_dir)
    except OSError:
        entries = []

    for entry in entries:
        vendor_path = os.path.join(pci_dir, entry, "vendor")
        try:
            with open(vendor_path, encoding="utf-8", errors="ignore") as fh:
                vendor = fh.read().strip().lower()
        except OSError:
            continue
        if vendor in _VM_PCI_VENDORS:
            return True

    return False


def _configure_linux_gtk_runtime(
    dmi_dir: str = "/sys/class/dmi/id",
    pci_dir: str = "/sys/bus/pci/devices",
) -> None:
    """Select Cairo GSK renderer inside Linux VMs where GTK 4 EGL/Vulkan blanks windows."""
    if not sys.platform.startswith("linux"):
        return
    if os.environ.get("GSK_RENDERER", "").strip():
        return
    if _is_linux_virtualized_gpu(dmi_dir=dmi_dir, pci_dir=pci_dir):
        os.environ["GSK_RENDERER"] = "cairo"


_configure_windows_gtk_runtime()
_configure_macos_gtk_runtime()
_configure_linux_gtk_runtime()
