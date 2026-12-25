"""Headless add-on discovery, validation, remote download, and local installation.

Supports installing EstiSketch add-ons from:
- JSON catalog registries and direct HTTP(S) URLs (``.zip``, ``.whl``, ``.tar.gz``, ``.py``)
- Local directories (including ``pyproject.toml`` entry-point packages, package directories
  with ``__init__.py``, or extracted wheels)
- Local archives (``.zip``, ``.whl``, ``.tar.gz``, ``.tgz``) and single ``.py`` plugin files

This module is strictly free of GTK/Cairo imports.
"""

from __future__ import annotations

import ast
import configparser
from dataclasses import asdict, dataclass
from email.parser import Parser as EmailHeaderParser
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import sys
import tarfile
import tempfile
from urllib.parse import unquote, urlparse
import urllib.request
import zipfile

try:
    import tomllib  # Python 3.11+
except ModuleNotFoundError:  # pragma: no cover - Python 3.10 fallback
    tomllib = None  # type: ignore[assignment]

from .. import config as app_config
from ..update_checker import is_newer_version
from ..version import __version__

ADDON_MANIFEST_NAME = "addon_manifest.json"
ENTRY_POINT_GROUP = "estisketch.plugins"
DEFAULT_ADDON_REGISTRY_URL = app_config.DEFAULT_ADDON_REGISTRY_URL
_MAX_CATALOG_BYTES = 10 * 1024 * 1024
_MAX_DOWNLOAD_BYTES = 50 * 1024 * 1024
_COPY_IGNORE_PATTERNS = shutil.ignore_patterns(
    ".git",
    "__pycache__",
    "*.pyc",
    "*.pyo",
    ".venv",
    "venv",
    ".pytest_cache",
    "dist",
    "build",
    "*.egg-info",
    ".mypy_cache",
)


@dataclass(frozen=True)
class CatalogAddonEntry:
    """One add-on advertised by a remote JSON registry catalog."""

    addon_id: str
    name: str
    version: str
    description: str
    download_url: str
    author: str = ""
    homepage: str = ""
    min_estisketch_version: str = ""


@dataclass(frozen=True)
class InstalledAddonManifest:
    """Metadata describing an installed add-on inside the user plugins directory."""

    addon_id: str
    name: str
    version: str
    description: str
    entry_points: dict[str, str]
    python_paths: list[str]
    source: str
    install_path: Path
    min_estisketch_version: str = ""


@dataclass(frozen=True)
class InstallResult:
    """Result returned by local or URL add-on installation helpers."""

    success: bool
    addon_id: str
    name: str
    install_path: Path | None
    message: str
    requires_restart: bool = True


def _sanitize_dir_name(raw_name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", raw_name.strip()).strip("._-")
    return cleaned or "estisketch_addon"


def _validate_http_url(url: str) -> str:
    cleaned = url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError(f"Unsupported or invalid URL '{url}' (expected http:// or https://)")
    return cleaned


def _ast_has_plugin_entrypoint(py_path: Path) -> bool:
    """Return True when ``py_path`` defines ``create_plugin`` or ``PLUGIN`` at module level."""
    text = py_path.read_text(encoding="utf-8")
    tree = ast.parse(text, filename=str(py_path))
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "create_plugin":
            return True
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "PLUGIN":
                    return True
    return False


def _parse_pyproject_toml(pyproject_path: Path) -> tuple[dict[str, str], dict[str, str]]:
    """Extract ``(project_meta, entry_points)`` from a ``pyproject.toml`` file."""
    raw_text = pyproject_path.read_text(encoding="utf-8")
    project_meta: dict[str, str] = {}
    entry_points: dict[str, str] = {}

    if tomllib is not None:
        data = tomllib.loads(raw_text)
        project = data.get("project", {}) if isinstance(data, dict) else {}
        if isinstance(project, dict):
            for key in ("name", "version", "description"):
                val = project.get(key)
                if isinstance(val, str):
                    project_meta[key] = val
            eps = project.get("entry-points", {})
            if isinstance(eps, dict):
                group_eps = eps.get(ENTRY_POINT_GROUP, {})
                if isinstance(group_eps, dict):
                    for ep_name, ep_val in group_eps.items():
                        if isinstance(ep_name, str) and isinstance(ep_val, str):
                            entry_points[ep_name] = ep_val
        tool_cfg = data.get("tool", {}) if isinstance(data, dict) else {}
        estisketch_cfg = tool_cfg.get("estisketch", {}) if isinstance(tool_cfg, dict) else {}
        if isinstance(estisketch_cfg, dict):
            min_ver = estisketch_cfg.get("min_estisketch_version")
            if isinstance(min_ver, str):
                project_meta["min_estisketch_version"] = min_ver.strip()
        return project_meta, entry_points

    # Minimal Python 3.10 TOML section fallback when tomllib is absent.
    section = ""
    kv_re = re.compile(r'^([A-Za-z0-9._-]+)\s*=\s*["\']([^"\']+)["\']')
    for line in raw_text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("[") and stripped.endswith("]"):
            section = stripped[1:-1].strip()
            continue
        match = kv_re.match(stripped)
        if not match:
            continue
        k, v = match.group(1), match.group(2)
        if section == "project" and k in ("name", "version", "description"):
            project_meta[k] = v
        elif section == "tool.estisketch" and k == "min_estisketch_version":
            project_meta["min_estisketch_version"] = v.strip()
        elif section in (
            f'project.entry-points."{ENTRY_POINT_GROUP}"',
            f"project.entry-points.'{ENTRY_POINT_GROUP}'",
        ):
            entry_points[k] = v
    return project_meta, entry_points


def _parse_dist_info(root: Path) -> tuple[dict[str, str], dict[str, str]]:
    """Extract ``(project_meta, entry_points)`` from unpacked wheel ``*.dist-info``."""
    project_meta: dict[str, str] = {}
    entry_points: dict[str, str] = {}

    dist_dirs = sorted(p for p in root.iterdir() if p.is_dir() and p.name.endswith(".dist-info"))
    if not dist_dirs:
        return project_meta, entry_points
    dist_info = dist_dirs[0]

    meta_file = dist_info / "METADATA"
    if meta_file.is_file():
        headers = EmailHeaderParser().parsestr(
            meta_file.read_text(encoding="utf-8", errors="replace"),
            headersonly=True,
        )
        if headers.get("Name"):
            project_meta["name"] = str(headers["Name"]).strip()
        if headers.get("Version"):
            project_meta["version"] = str(headers["Version"]).strip()
        if headers.get("Summary"):
            project_meta["description"] = str(headers["Summary"]).strip()

    ep_file = dist_info / "entry_points.txt"
    if ep_file.is_file():
        parser = configparser.RawConfigParser()
        parser.read_string(ep_file.read_text(encoding="utf-8", errors="replace"))
        if parser.has_section(ENTRY_POINT_GROUP):
            for ep_name, ep_val in parser.items(ENTRY_POINT_GROUP):
                entry_points[ep_name.strip()] = ep_val.strip()
    return project_meta, entry_points


def inspect_addon_directory(source_dir: Path) -> InstalledAddonManifest:
    """Validate and describe an unpacked EstiSketch add-on directory.

    Supports ``addon_manifest.json``, ``pyproject.toml`` entry-point repos,
    unpacked wheel ``*.dist-info`` bundles, and legacy ``__init__.py`` packages.

    Raises:
        ValueError: If ``source_dir`` does not contain a valid EstiSketch add-on.
    """
    if not source_dir.is_dir():
        raise ValueError(f"Add-on source path is not a directory: '{source_dir}'")

    manifest_file = source_dir / ADDON_MANIFEST_NAME
    if manifest_file.is_file():
        data = json.loads(manifest_file.read_text(encoding="utf-8"))
        eps = dict(data.get("entry_points", {}))
        py_paths = [str(p) for p in data.get("python_paths", ["."])]
        if eps:
            return InstalledAddonManifest(
                addon_id=str(data.get("addon_id") or next(iter(eps))),
                name=str(data.get("name") or source_dir.name),
                version=str(data.get("version") or "0.0.0"),
                description=str(data.get("description") or ""),
                entry_points=eps,
                python_paths=py_paths,
                source=str(data.get("source") or "user"),
                install_path=source_dir,
                min_estisketch_version=str(data.get("min_estisketch_version") or "").strip(),
            )

    pyproject_file = source_dir / "pyproject.toml"
    if pyproject_file.is_file():
        meta, eps = _parse_pyproject_toml(pyproject_file)
        if eps:
            py_paths = ["src"] if (source_dir / "src").is_dir() else ["."]
            addon_id = meta.get("name") or next(iter(eps))
            return InstalledAddonManifest(
                addon_id=_sanitize_dir_name(addon_id),
                name=meta.get("name") or source_dir.name,
                version=meta.get("version") or "0.0.0",
                description=meta.get("description") or "",
                entry_points=eps,
                python_paths=py_paths,
                source="user",
                install_path=source_dir,
                min_estisketch_version=meta.get("min_estisketch_version", "").strip(),
            )

    dist_meta, dist_eps = _parse_dist_info(source_dir)
    if dist_eps:
        addon_id = dist_meta.get("name") or next(iter(dist_eps))
        return InstalledAddonManifest(
            addon_id=_sanitize_dir_name(addon_id),
            name=dist_meta.get("name") or source_dir.name,
            version=dist_meta.get("version") or "0.0.0",
            description=dist_meta.get("description") or "",
            entry_points=dist_eps,
            python_paths=["."],
            source="user",
            install_path=source_dir,
        )

    init_file = source_dir / "__init__.py"
    if init_file.is_file() and _ast_has_plugin_entrypoint(init_file):
        return InstalledAddonManifest(
            addon_id=_sanitize_dir_name(source_dir.name),
            name=source_dir.name,
            version="",
            description="",
            entry_points={},
            python_paths=[],
            source="user",
            install_path=source_dir,
        )

    raise ValueError(
        f"'{source_dir.name}' is not a valid EstiSketch add-on: missing "
        f"[project.entry-points.\"{ENTRY_POINT_GROUP}\"] or create_plugin()"
    )


_MACHO_MAGICS: tuple[bytes, ...] = (
    b"\xfe\xed\xfa\xce",
    b"\xfe\xed\xfa\xcf",
    b"\xce\xfa\xed\xfe",
    b"\xcf\xfa\xed\xfe",
    b"\xca\xfe\xba\xbe",
    b"\xbe\xba\xfe\xca",
)


def _friendly_platform_name(platform_name: str) -> str:
    """Return a human-readable OS label for a ``sys.platform`` string."""
    if platform_name == "win32":
        return "Windows"
    if platform_name == "darwin":
        return "macOS"
    if platform_name.startswith("linux"):
        return "Linux"
    return platform_name


def _classify_native_extension(ext_path: Path) -> tuple[str, set[str]]:
    """Classify a compiled Python extension into ``(os_label, platform_prefixes)``."""
    suffix = ext_path.suffix.lower()
    if suffix == ".pyd":
        return "Windows", {"win32"}
    if suffix == ".dylib":
        return "macOS", {"darwin"}
    try:
        with open(ext_path, "rb") as fp:
            magic = fp.read(4)
    except OSError:
        magic = b""
    if magic == b"\x7fELF":
        return "Linux", {"linux"}
    if magic in _MACHO_MAGICS:
        return "macOS", {"darwin"}
    return "Linux/macOS", {"linux", "darwin"}


def _platform_matches(target_platform: str, prefixes: set[str]) -> bool:
    """Return True when ``target_platform`` matches one of ``prefixes``."""
    return any(
        target_platform == prefix or target_platform.startswith(prefix)
        for prefix in prefixes
    )


def check_host_version_compatibility(
    min_estisketch_version: str,
    *,
    host_version: str | None = None,
) -> str | None:
    """Return the normalized required host version if running EstiSketch is too old."""
    required = str(min_estisketch_version or "").strip().lstrip("vV")
    if not required:
        return None
    current = str(host_version if host_version is not None else __version__).strip()
    if not current:
        return None
    if is_newer_version(required, current):
        return required
    return None


def check_bundle_platform_compatibility(
    bundle_dir: Path,
    manifest: InstalledAddonManifest,
    *,
    platform: str | None = None,
) -> str | None:
    """Return an actionable error if ``manifest`` only ships native binaries for another OS.

    Pure-Python entry points (``.py`` module or package ``__init__.py``) are always
    considered compatible, and bundles that include a matching native binary alongside
    other OS binaries (universal archives) pass cleanly.
    """
    if not manifest.entry_points:
        return None

    target_platform = platform if platform is not None else sys.platform
    base_resolved = bundle_dir.resolve()
    search_dirs: list[Path] = []
    for rel_path in manifest.python_paths:
        candidate = (bundle_dir / rel_path).resolve()
        is_inside = candidate == base_resolved or base_resolved in candidate.parents
        if is_inside and candidate.is_dir():
            search_dirs.append(candidate)
    if not search_dirs:
        return None

    for ep_spec in manifest.entry_points.values():
        top_mod = ep_spec.partition(":")[0].strip().split(".")[0]
        if not top_mod:
            continue
        has_pure_py = any(
            (sdir / f"{top_mod}.py").is_file() or (sdir / top_mod / "__init__.py").is_file()
            for sdir in search_dirs
        )
        if has_pure_py:
            continue

        native_files: list[Path] = []
        for sdir in search_dirs:
            for item in sorted(sdir.iterdir(), key=lambda p: p.name):
                if not item.is_file():
                    continue
                if item.suffix.lower() not in (".pyd", ".so", ".dylib"):
                    continue
                if item.stem == top_mod or item.name.startswith(f"{top_mod}."):
                    native_files.append(item)

        if not native_files:
            continue

        found_platforms: list[str] = []
        found_files: list[str] = []
        matched = False
        for native_path in native_files:
            os_label, prefixes = _classify_native_extension(native_path)
            if os_label not in found_platforms:
                found_platforms.append(os_label)
            found_files.append(native_path.name)
            if _platform_matches(target_platform, prefixes):
                matched = True

        if not matched:
            target_label = _friendly_platform_name(target_platform)
            platforms_desc = "/".join(found_platforms)
            files_desc = ", ".join(found_files)
            addon_label = manifest.name or manifest.addon_id
            return (
                f"Add-on '{addon_label}' only includes native binaries for "
                f"{platforms_desc} ({files_desc}) and cannot run on {target_label}. "
                f"Install a {target_label} or universal add-on archive."
            )

    return None


def _validate_archive_member(member_name: str, dest_resolved: Path) -> Path:
    posix = PurePosixPath(member_name.replace("\\", "/"))
    if posix.is_absolute() or ".." in posix.parts or (posix.parts and ":" in posix.parts[0]):
        raise ValueError(f"Unsafe archive path detected: '{member_name}'")
    target = (dest_resolved / Path(*posix.parts)).resolve()
    if target != dest_resolved and dest_resolved not in target.parents:
        raise ValueError(f"Archive path escapes extraction directory: '{member_name}'")
    return target


def _safe_extract_zip(archive_path: Path, dest_dir: Path) -> None:
    dest_resolved = dest_dir.resolve()
    with zipfile.ZipFile(archive_path, "r") as zf:
        for info in zf.infolist():
            target = _validate_archive_member(info.filename, dest_resolved)
            # Reject symlinks stored inside zip archives (Unix external attributes mode 0120000).
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError(f"Symlink entries are not permitted in add-ons: '{info.filename}'")
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info, "r") as src_fp, open(target, "wb") as dst_fp:
                    shutil.copyfileobj(src_fp, dst_fp)


def _safe_extract_tar(archive_path: Path, dest_dir: Path) -> None:
    dest_resolved = dest_dir.resolve()
    with tarfile.open(archive_path, "r:*") as tf:
        for member in tf.getmembers():
            if member.issym() or member.islnk():
                raise ValueError(f"Symbolic/hard links are not permitted in add-ons: '{member.name}'")
            target = _validate_archive_member(member.name, dest_resolved)
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
            elif member.isfile():
                src_fp = tf.extractfile(member)
                if src_fp is None:
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                with src_fp, open(target, "wb") as dst_fp:
                    shutil.copyfileobj(src_fp, dst_fp)


def _unwrap_extracted_root(extract_dir: Path) -> Path:
    """Return the add-on root inside ``extract_dir``, unwrapping a single wrapper dir."""
    children = [p for p in extract_dir.iterdir() if p.name != "__MACOSX"]
    if len(children) == 1 and children[0].is_dir():
        return children[0]
    return extract_dir


def _write_manifest(dest_dir: Path, manifest: InstalledAddonManifest) -> None:
    payload: dict[str, object] = dict(asdict(manifest))
    payload["install_path"] = str(dest_dir)
    (dest_dir / ADDON_MANIFEST_NAME).write_text(
        json.dumps(payload, indent=2),
        encoding="utf-8",
    )


def _install_directory_bundle(
    source_dir: Path,
    plugins_dir: Path,
    overwrite: bool,
) -> InstallResult:
    manifest = inspect_addon_directory(source_dir)
    compat_error = check_bundle_platform_compatibility(source_dir, manifest)
    if compat_error is not None:
        raise ValueError(compat_error)
    dest_dir = plugins_dir / _sanitize_dir_name(manifest.addon_id)

    if dest_dir.exists():
        if not overwrite:
            raise FileExistsError(f"Add-on directory already exists: '{dest_dir}'")
        if source_dir.resolve() != dest_dir.resolve():
            shutil.rmtree(dest_dir)

    if source_dir.resolve() != dest_dir.resolve():
        shutil.copytree(source_dir, dest_dir, ignore=_COPY_IGNORE_PATTERNS)

    if manifest.entry_points:
        _write_manifest(dest_dir, manifest)

    return InstallResult(
        success=True,
        addon_id=manifest.addon_id,
        name=manifest.name,
        install_path=dest_dir,
        message=f"Installed '{manifest.name}' to {dest_dir}",
        requires_restart=True,
    )


def install_from_local_path(
    source: Path | str,
    plugins_dir: Path | None = None,
    *,
    overwrite: bool = True,
) -> InstallResult:
    """Install an EstiSketch add-on from a local folder, archive, or ``.py`` file.

    Args:
        source: Path to a plugin directory, ``.zip``, ``.whl``, ``.tar.gz``/``.tgz``,
            or single ``.py`` module.
        plugins_dir: Target plugins directory. Defaults to user plugins directory.
        overwrite: Whether to replace an existing add-on with the same target name.

    Returns:
        ``InstallResult`` describing the installed add-on and target path.

    Raises:
        FileNotFoundError: If ``source`` does not exist.
        ValueError: If ``source`` is unsupported, unsafe, or lacks an add-on entrypoint.
    """
    src_path = Path(source)
    if not src_path.exists():
        raise FileNotFoundError(f"Add-on source not found: '{src_path}'")

    target_dir = plugins_dir if plugins_dir is not None else app_config.get_plugins_dir()
    target_dir.mkdir(parents=True, exist_ok=True)

    if src_path.is_dir():
        return _install_directory_bundle(src_path, target_dir, overwrite=overwrite)

    name_lower = src_path.name.lower()
    if name_lower.endswith(".py"):
        if not _ast_has_plugin_entrypoint(src_path):
            raise ValueError(
                f"'{src_path.name}' defines neither create_plugin() nor PLUGIN"
            )
        dest_file = target_dir / src_path.name
        if dest_file.exists() and not overwrite:
            raise FileExistsError(f"Plugin file already exists: '{dest_file}'")
        shutil.copy2(src_path, dest_file)
        return InstallResult(
            success=True,
            addon_id=src_path.stem,
            name=src_path.stem,
            install_path=dest_file,
            message=f"Installed '{src_path.name}' to {dest_file}",
            requires_restart=True,
        )

    is_zip = name_lower.endswith(".zip") or name_lower.endswith(".whl")
    is_tar = any((
        name_lower.endswith(".tar.gz"),
        name_lower.endswith(".tgz"),
        name_lower.endswith(".tar"),
    ))
    if not is_zip and not is_tar:
        raise ValueError(
            f"Unsupported add-on format '{src_path.name}'. "
            "Supported formats: directory, .zip, .whl, .tar.gz, .tgz, or .py"
        )

    with tempfile.TemporaryDirectory(prefix="estisketch_addon_") as tmp_str:
        extract_dir = Path(tmp_str) / "extracted"
        extract_dir.mkdir(parents=True, exist_ok=True)
        if is_zip:
            _safe_extract_zip(src_path, extract_dir)
        else:
            _safe_extract_tar(src_path, extract_dir)
        addon_root = _unwrap_extracted_root(extract_dir)
        return _install_directory_bundle(addon_root, target_dir, overwrite=overwrite)


def _infer_download_filename(url: str, headers: dict[str, str], prefix_bytes: bytes) -> str:
    cd_header = headers.get("content-disposition", "")
    cd_match = re.search(r'filename="?([^";\r\n]+)"?', cd_header)
    if cd_match:
        return Path(cd_match.group(1).strip()).name

    url_path_name = Path(unquote(urlparse(url).path)).name
    if any(
        url_path_name.lower().endswith(ext)
        for ext in (".zip", ".whl", ".tar.gz", ".tgz", ".tar", ".py")
    ):
        return url_path_name

    if prefix_bytes.startswith(b"PK\x03\x04"):
        return f"{_sanitize_dir_name(url_path_name or 'addon')}.zip"
    if prefix_bytes.startswith(b"\x1f\x8b"):
        return f"{_sanitize_dir_name(url_path_name or 'addon')}.tar.gz"
    return f"{_sanitize_dir_name(url_path_name or 'addon')}.py"


def install_from_url(
    url: str,
    plugins_dir: Path | None = None,
    *,
    timeout: float = 30.0,
    overwrite: bool = True,
) -> InstallResult:
    """Download an add-on from an ``http://`` or ``https://`` URL and install it."""
    validated_url = _validate_http_url(url)
    req = urllib.request.Request(
        validated_url,
        headers={"User-Agent": f"EstiSketch-AddonManager/{__version__}"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw_headers = {str(k).lower(): str(v) for k, v in getattr(resp, "headers", {}).items()}
        chunks: list[bytes] = []
        total = 0
        while True:
            block = resp.read(65536)
            if not block:
                break
            total += len(block)
            if total > _MAX_DOWNLOAD_BYTES:
                raise ValueError("Remote add-on download exceeds 50 MB safety limit")
            chunks.append(block)
        payload = b"".join(chunks)

    filename = _infer_download_filename(validated_url, raw_headers, payload[:8])
    with tempfile.TemporaryDirectory(prefix="estisketch_dl_") as tmp_dir:
        download_path = Path(tmp_dir) / filename
        download_path.write_bytes(payload)
        return install_from_local_path(download_path, plugins_dir=plugins_dir, overwrite=overwrite)


def fetch_addon_catalog(
    registry_url: str,
    *,
    timeout: float = 15.0,
) -> list[CatalogAddonEntry]:
    """Fetch and parse a JSON add-on catalog from an ``http://`` or ``https://`` URL."""
    validated_url = _validate_http_url(registry_url)
    req = urllib.request.Request(
        validated_url,
        headers={"User-Agent": f"EstiSketch-AddonManager/{__version__}"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read(_MAX_CATALOG_BYTES + 1)
        if len(data) > _MAX_CATALOG_BYTES:
            raise ValueError("Add-on catalog response exceeds 10 MB limit")

    decoded = json.loads(data.decode("utf-8"))
    raw_entries = decoded.get("addons", []) if isinstance(decoded, dict) else decoded
    if not isinstance(raw_entries, list):
        raise ValueError("Add-on catalog JSON must be a list or contain an 'addons' list")

    entries: list[CatalogAddonEntry] = []
    for item in raw_entries:
        if not isinstance(item, dict):
            continue
        addon_id = str(item.get("id") or item.get("addon_id") or "").strip()
        name = str(item.get("name") or addon_id).strip()
        download_url = str(item.get("download_url") or item.get("url") or "").strip()
        if not addon_id or not name or not download_url:
            continue
        entries.append(
            CatalogAddonEntry(
                addon_id=addon_id,
                name=name,
                version=str(item.get("version") or "0.0.0"),
                description=str(item.get("description") or ""),
                download_url=download_url,
                author=str(item.get("author") or ""),
                homepage=str(item.get("homepage") or ""),
                min_estisketch_version=str(item.get("min_estisketch_version") or ""),
            )
        )
    return entries


def discover_installed_manifests(plugins_dir: Path | None = None) -> list[InstalledAddonManifest]:
    """Return manifests for user-installed add-ons inside ``plugins_dir``."""
    target_dir = plugins_dir if plugins_dir is not None else app_config.get_plugins_dir()
    if not target_dir.is_dir():
        return []

    manifests: list[InstalledAddonManifest] = []
    for entry in sorted(target_dir.iterdir(), key=lambda p: p.name):
        if entry.name.startswith("_"):
            continue
        if entry.is_file() and entry.suffix == ".py":
            manifests.append(
                InstalledAddonManifest(
                    addon_id=entry.stem,
                    name=entry.stem,
                    version="",
                    description="",
                    entry_points={},
                    python_paths=[],
                    source="user",
                    install_path=entry,
                )
            )
        elif entry.is_dir():
            try:
                manifests.append(inspect_addon_directory(entry))
            except ValueError:
                continue
    return manifests


def uninstall_addon(install_path: Path, plugins_dir: Path | None = None) -> None:
    """Safely remove a user-installed add-on file, directory, or symlink inside ``plugins_dir``.

    Symlinks are unlinked directly so linked development repositories are preserved.

    Raises:
        ValueError: If ``install_path`` does not reside directly inside ``plugins_dir``.
        FileNotFoundError: If ``install_path`` does not exist.
    """
    base_dir = (plugins_dir if plugins_dir is not None else app_config.get_plugins_dir()).resolve()
    raw_target = Path(install_path)
    if raw_target.is_symlink():
        if raw_target.name in ("", ".", "..") or raw_target.parent.resolve() != base_dir:
            raise ValueError(
                f"Refusing to remove '{raw_target}': symlink must reside directly inside '{base_dir}'"
            )
        raw_target.unlink()
        return

    target = raw_target.resolve()
    if target == base_dir or target.parent != base_dir:
        raise ValueError(
            f"Refusing to remove '{target}': path must reside directly inside '{base_dir}'"
        )
    if not target.exists():
        raise FileNotFoundError(f"Add-on path does not exist: '{target}'")

    if target.is_dir():
        shutil.rmtree(target)
    else:
        target.unlink()
