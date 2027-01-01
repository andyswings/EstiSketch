"""Headless `.esk-pack` ZIP asset library manager, validator, and pack builder.

This module intentionally contains zero ``gi``, ``Gtk``, ``cairo``, or ``bpy``
imports so pack validation, installation, toggling, and removal can be tested
headlessly under standard ``pytest``.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import tempfile
import zipfile

from .config import CONFIG_FILE, get_config_dir, load_config, save_config
from .plugins.installer import check_host_version_compatibility
from .security_utils import (
    extract_zip_member_bounded,
    read_zip_member_bounded,
    validate_zip_metadata,
)
from .version import __version__

CANONICAL_MATERIAL_SLOTS: tuple[str, ...] = (
    "Body",
    "PrimaryWood",
    "AccentWood",
    "Countertop",
    "Porcelain",
    "Stainless",
    "Chrome",
    "MatteBlack",
    "Glass",
    "Upholstery",
    "Cushion",
    "Bedding",
    "Pillow",
    "Screen",
    "Foliage",
    "Terracotta",
    "Rug",
)

ALLOWED_PACK_LICENSES: frozenset[str] = frozenset(
    {
        "CC0-1.0",
        "MIT",
        "CC-BY-4.0",
        "Apache-2.0",
        "BSD-3-Clause",
        "BSD-2-Clause",
    }
)

_PROHIBITED_LICENSE_TOKENS: tuple[str, ...] = (
    "AGPL",
    "LGPL",
    "GPL",
    "CC-BY-NC",
    "CC-BY-ND",
    "-NC",
    "-ND",
)

_SAFE_PACK_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


@dataclass(frozen=True)
class PackMetadata:
    """Metadata describing an installed or validated `.esk-pack` asset pack."""

    pack_id: str
    name: str
    version: str
    author: str = ""
    description: str = ""
    license: str = "CC0-1.0"
    min_estisketch_version: str = ""
    asset_count: int = 0
    enabled: bool = True
    install_dir: Path | None = None


@dataclass(frozen=True)
class PackValidationResult:
    """Validation outcome returned by :func:`validate_esk_pack_zip`."""

    valid: bool
    metadata: PackMetadata | None = None
    errors: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class CatalogPackEntry:
    """Optional downloadable release pack entry displayed in Pack Manager UI."""

    pack_id: str
    name: str
    description: str
    license: str
    releases_url: str


CURATED_RELEASE_PACKS: tuple[CatalogPackEntry, ...] = (
    CatalogPackEntry(
        pack_id="landscaping_exterior",
        name="Landscaping & Exterior Decor Pack",
        description="Trees, shrubs, planters, patio seating, outdoor kitchens, and site props.",
        license="CC0-1.0",
        releases_url="https://github.com/EstiSketch/EstiSketch/releases",
    ),
    CatalogPackEntry(
        pack_id="commercial_office",
        name="Commercial & Office Pack",
        description="Workstations, conference tables, reception desks, and task seating.",
        license="CC0-1.0",
        releases_url="https://github.com/EstiSketch/EstiSketch/releases",
    ),
    CatalogPackEntry(
        pack_id="traditional_craftsman",
        name="Traditional & Craftsman Decor Pack",
        description="Classic millwork seating, pedestal tables, lighting, and accent decor.",
        license="CC0-1.0",
        releases_url="https://github.com/EstiSketch/EstiSketch/releases",
    ),
)


def _sanitize_zip_member(member: str) -> str:
    """Validate an archive member path, rejecting absolute paths and ``..`` traversal."""
    cleaned = member.replace("\\", "/").strip()
    if not cleaned or cleaned.startswith("/"):
        raise ValueError(f"Unsafe archive member path '{member}'")
    posix = PurePosixPath(cleaned)
    if ".." in posix.parts:
        raise ValueError(f"Directory traversal in archive member '{member}'")
    return str(posix)


def _validate_pack_id(raw_id: object) -> str:
    """Validate and normalize a safe lowercase pack identifier."""
    pack_id = str(raw_id or "").strip().lower()
    if not _SAFE_PACK_ID_RE.match(pack_id):
        raise ValueError(
            f"Invalid pack id '{raw_id}' (expected lowercase letters, digits, '-' or '_')."
        )
    return pack_id


def _is_license_allowed(raw_license: str) -> bool:
    """Return ``True`` if ``raw_license`` is on the allow-list and contains no banned tokens."""
    text = str(raw_license or "").strip()
    if not text:
        return False
    upper = text.upper()
    if any(tok in upper for tok in _PROHIBITED_LICENSE_TOKENS):
        return False
    return text in ALLOWED_PACK_LICENSES


def _read_config_file(config_dir: str | Path | None) -> dict[str, object]:
    if config_dir is None:
        return load_config()
    cfg_file = Path(config_dir) / Path(CONFIG_FILE).name
    if not cfg_file.is_file():
        return {}
    try:
        raw = json.loads(cfg_file.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_config_file(config_dir: str | Path | None, data: dict[str, object]) -> None:
    if config_dir is None:
        save_config(data)
        return
    cfg_dir = Path(config_dir)
    cfg_dir.mkdir(parents=True, exist_ok=True)
    cfg_file = cfg_dir / Path(CONFIG_FILE).name
    cfg_file.write_text(json.dumps(data, indent=2), encoding="utf-8")


def get_asset_packs_dir(config_dir: str | Path | None = None) -> Path:
    """Return the writable directory where `.esk-pack` libraries are installed."""
    base = Path(config_dir) if config_dir is not None else Path(get_config_dir())
    return base / "assets_3d" / "packs"


def get_disabled_asset_packs(
    config_dir: str | Path | None = None,
    config_ns: object | None = None,
) -> list[str]:
    """Return the persisted list of disabled asset pack identifiers."""
    if config_ns is not None and hasattr(config_ns, "DISABLED_ASSET_PACKS"):
        raw = getattr(config_ns, "DISABLED_ASSET_PACKS")
        if isinstance(raw, list):
            return [str(x).strip().lower() for x in raw if str(x).strip()]
    cfg = _read_config_file(config_dir)
    raw = cfg.get("DISABLED_ASSET_PACKS")
    if not isinstance(raw, list):
        return []
    return [str(x).strip().lower() for x in raw if str(x).strip()]


def validate_esk_pack_zip(
    zip_path: str | Path,
    *,
    current_host_version: str = __version__,
) -> PackValidationResult:
    """Validate an `.esk-pack` ZIP archive against structure, safety, and license rules.

    Args:
        zip_path: Path to the candidate `.esk-pack` or `.zip` file.
        current_host_version: Running EstiSketch version for compatibility checking.

    Returns:
        :class:`PackValidationResult` describing validity, metadata, errors, and warnings.
    """
    src = Path(zip_path)
    if not src.is_file():
        return PackValidationResult(valid=False, errors=(f"Pack file not found: {src}",))

    errors: list[str] = []
    warnings: list[str] = []

    try:
        with zipfile.ZipFile(src, "r") as zf:
            try:
                validate_zip_metadata(zf)
            except ValueError as exc:
                return PackValidationResult(valid=False, errors=(str(exc),))
            running_total = [0]
            raw_names = zf.namelist()
            names: set[str] = set()
            for raw_name in raw_names:
                try:
                    safe_name = _sanitize_zip_member(raw_name)
                except ValueError as exc:
                    return PackValidationResult(valid=False, errors=(str(exc),))
                if not raw_name.endswith("/"):
                    names.add(safe_name)

            for required in ("pack.json", "manifest.json", "LICENSES.md"):
                if required not in names:
                    errors.append(f"Missing required archive file '{required}'.")
            if errors:
                return PackValidationResult(valid=False, errors=tuple(errors))

            try:
                pack_doc = json.loads(
                    read_zip_member_bounded(zf, "pack.json", running_total=running_total).decode(
                        "utf-8"
                    )
                )
            except (UnicodeDecodeError, ValueError) as exc:
                return PackValidationResult(
                    valid=False, errors=(f"Invalid pack.json: {exc}",)
                )
            if not isinstance(pack_doc, dict):
                return PackValidationResult(valid=False, errors=("pack.json must be an object.",))

            try:
                pack_id = _validate_pack_id(pack_doc.get("id"))
            except ValueError as exc:
                errors.append(str(exc))
                pack_id = ""
            name = str(pack_doc.get("name") or "").strip()
            version = str(pack_doc.get("version") or "").strip()
            author = str(pack_doc.get("author") or "").strip()
            description = str(pack_doc.get("description") or "").strip()
            pack_license = str(pack_doc.get("license") or "CC0-1.0").strip()
            min_host = str(pack_doc.get("min_estisketch_version") or "").strip()

            if not name:
                errors.append("pack.json is missing required field 'name'.")
            if not version:
                errors.append("pack.json is missing required field 'version'.")
            if not _is_license_allowed(pack_license):
                errors.append(f"Disallowed or missing pack license '{pack_license}'.")

            if min_host:
                required_host = check_host_version_compatibility(
                    min_host, host_version=current_host_version
                )
                if required_host is not None:
                    errors.append(
                        f"Pack requires EstiSketch v{required_host} or newer "
                        f"(running v{current_host_version})."
                    )

            try:
                manifest_doc = json.loads(
                    read_zip_member_bounded(
                        zf, "manifest.json", running_total=running_total
                    ).decode("utf-8")
                )
            except (UnicodeDecodeError, ValueError) as exc:
                return PackValidationResult(
                    valid=False, errors=(f"Invalid manifest.json: {exc}",)
                )
            if not isinstance(manifest_doc, dict):
                return PackValidationResult(
                    valid=False, errors=("manifest.json must be an object.",)
                )

            if manifest_doc.get("schema_version") != 2:
                errors.append("manifest.json must declare schema_version == 2.")
            assets_map = manifest_doc.get("assets")
            if not isinstance(assets_map, dict) or not assets_map:
                errors.append("manifest.json must contain a non-empty 'assets' object.")
                assets_map = {}

            for sym, entry in assets_map.items():
                if not isinstance(entry, dict):
                    errors.append(f"Asset '{sym}' entry must be an object.")
                    continue
                entry_lic = str(entry.get("license") or pack_license).strip()
                if not _is_license_allowed(entry_lic):
                    errors.append(f"Asset '{sym}' has disallowed license '{entry_lic}'.")
                glb_rel = str(entry.get("glb") or "").strip()
                if not glb_rel:
                    errors.append(f"Asset '{sym}' is missing required 'glb' path.")
                else:
                    try:
                        safe_glb = _sanitize_zip_member(glb_rel)
                    except ValueError as exc:
                        errors.append(f"Asset '{sym}': {exc}")
                    else:
                        if safe_glb not in names:
                            errors.append(
                                f"Asset '{sym}' references missing GLB '{safe_glb}'."
                            )

            try:
                licenses_text = (
                    read_zip_member_bounded(
                        zf, "LICENSES.md", running_total=running_total
                    )
                    .decode("utf-8", errors="replace")
                    .strip()
                )
            except ValueError as exc:
                return PackValidationResult(valid=False, errors=(str(exc),))
            if not licenses_text:
                errors.append("LICENSES.md cannot be empty.")

            if errors:
                return PackValidationResult(
                    valid=False, errors=tuple(errors), warnings=tuple(warnings)
                )

            meta = PackMetadata(
                pack_id=pack_id,
                name=name,
                version=version,
                author=author,
                description=description,
                license=pack_license,
                min_estisketch_version=min_host,
                asset_count=len(assets_map),
                enabled=True,
                install_dir=None,
            )
            return PackValidationResult(valid=True, metadata=meta, warnings=tuple(warnings))
    except zipfile.BadZipFile as exc:
        return PackValidationResult(valid=False, errors=(f"Not a valid ZIP archive: {exc}",))
    except OSError as exc:
        return PackValidationResult(valid=False, errors=(f"Failed to read pack file: {exc}",))


def build_esk_pack_zip(
    output_path: str | Path,
    pack_meta: dict[str, object],
    manifest_dict: dict[str, object],
    asset_files: dict[str, bytes],
    licenses_md: str,
) -> Path:
    """Create a validated `.esk-pack` ZIP archive at ``output_path``."""
    dest = Path(output_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest.with_suffix(dest.suffix + ".tmp")

    manifest_out = dict(manifest_dict)
    manifest_out.setdefault("schema_version", 2)

    with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("pack.json", json.dumps(pack_meta, indent=2, sort_keys=True))
        zf.writestr("manifest.json", json.dumps(manifest_out, indent=2, sort_keys=True))
        zf.writestr("LICENSES.md", licenses_md.strip() + "\n")
        for rel, data in sorted(asset_files.items()):
            zf.writestr(_sanitize_zip_member(rel), data)

    result = validate_esk_pack_zip(tmp_path)
    if not result.valid:
        tmp_path.unlink(missing_ok=True)
        raise ValueError("Invalid .esk-pack: " + "; ".join(result.errors))
    tmp_path.replace(dest)
    return dest


def _set_pack_disabled_flag(
    pack_id: str,
    disabled: bool,
    *,
    config_dir: str | Path | None = None,
    config_ns: object | None = None,
) -> list[str]:
    current = get_disabled_asset_packs(config_dir=config_dir, config_ns=config_ns)
    norm_id = pack_id.strip().lower()
    if disabled:
        updated = current if norm_id in current else sorted(current + [norm_id])
    else:
        updated = [p for p in current if p != norm_id]

    cfg = _read_config_file(config_dir)
    cfg["DISABLED_ASSET_PACKS"] = list(updated)
    _write_config_file(config_dir, cfg)
    if config_ns is not None:
        setattr(config_ns, "DISABLED_ASSET_PACKS", list(updated))
    return updated


def install_esk_pack(
    zip_path: str | Path,
    *,
    config_dir: str | Path | None = None,
    config_ns: object | None = None,
) -> PackMetadata:
    """Validate and atomically install an `.esk-pack` archive, then reload catalog."""
    validation = validate_esk_pack_zip(zip_path)
    if not validation.valid or validation.metadata is None:
        raise ValueError("Invalid .esk-pack: " + "; ".join(validation.errors))

    meta = validation.metadata
    packs_dir = get_asset_packs_dir(config_dir)
    packs_dir.mkdir(parents=True, exist_ok=True)
    target_dir = packs_dir / meta.pack_id
    staging_dir = Path(tempfile.mkdtemp(prefix=f".staging_{meta.pack_id}_", dir=str(packs_dir)))

    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            validate_zip_metadata(zf)
            running_total = [0]
            for info in zf.infolist():
                if info.is_dir():
                    continue
                safe_rel = _sanitize_zip_member(info.filename)
                out_file = staging_dir / safe_rel
                extract_zip_member_bounded(
                    zf,
                    info,
                    out_file,
                    running_total=running_total,
                )

        if target_dir.exists():
            shutil.rmtree(target_dir)
        staging_dir.replace(target_dir)
    except Exception:
        if staging_dir.exists():
            shutil.rmtree(staging_dir, ignore_errors=True)
        raise

    _set_pack_disabled_flag(
        meta.pack_id, False, config_dir=config_dir, config_ns=config_ns
    )
    from .fixtures_catalog import reload_fixture_catalog

    reload_fixture_catalog(config_dir=config_dir)
    return PackMetadata(
        pack_id=meta.pack_id,
        name=meta.name,
        version=meta.version,
        author=meta.author,
        description=meta.description,
        license=meta.license,
        min_estisketch_version=meta.min_estisketch_version,
        asset_count=meta.asset_count,
        enabled=True,
        install_dir=target_dir,
    )


def uninstall_esk_pack(
    pack_id: str,
    *,
    config_dir: str | Path | None = None,
    config_ns: object | None = None,
) -> bool:
    """Remove an installed `.esk-pack` directory, clear disabled flag, and reload catalog."""
    safe_id = _validate_pack_id(pack_id)
    target_dir = get_asset_packs_dir(config_dir) / safe_id
    existed = target_dir.is_dir()
    if existed:
        shutil.rmtree(target_dir)
    _set_pack_disabled_flag(
        safe_id, False, config_dir=config_dir, config_ns=config_ns
    )
    from .fixtures_catalog import reload_fixture_catalog

    reload_fixture_catalog(config_dir=config_dir)
    return existed


def discover_installed_packs(
    *,
    config_dir: str | Path | None = None,
    disabled_ids: list[str] | set[str] | None = None,
) -> list[PackMetadata]:
    """Return metadata for all installed `.esk-pack` directories sorted by name."""
    packs_dir = get_asset_packs_dir(config_dir)
    if not packs_dir.is_dir():
        return []
    disabled = (
        {str(x).strip().lower() for x in disabled_ids}
        if disabled_ids is not None
        else set(get_disabled_asset_packs(config_dir=config_dir))
    )
    results: list[PackMetadata] = []
    for sub in sorted(packs_dir.iterdir()):
        if not sub.is_dir() or sub.name.startswith("."):
            continue
        pack_json = sub / "pack.json"
        manifest_json = sub / "manifest.json"
        if not pack_json.is_file() or not manifest_json.is_file():
            continue
        try:
            pdoc = json.loads(pack_json.read_text(encoding="utf-8"))
            mdoc = json.loads(manifest_json.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(pdoc, dict) or not isinstance(mdoc, dict):
            continue
        pack_id = str(pdoc.get("id") or sub.name).strip().lower()
        assets_map = mdoc.get("assets") if mdoc.get("schema_version") == 2 else mdoc
        asset_count = len(assets_map) if isinstance(assets_map, dict) else 0
        results.append(
            PackMetadata(
                pack_id=pack_id,
                name=str(pdoc.get("name") or pack_id),
                version=str(pdoc.get("version") or "0.0.0"),
                author=str(pdoc.get("author") or ""),
                description=str(pdoc.get("description") or ""),
                license=str(pdoc.get("license") or "CC0-1.0"),
                min_estisketch_version=str(pdoc.get("min_estisketch_version") or ""),
                asset_count=asset_count,
                enabled=(pack_id not in disabled),
                install_dir=sub,
            )
        )
    results.sort(key=lambda m: (m.name.lower(), m.pack_id))
    return results


def set_pack_enabled(
    pack_id: str,
    enabled: bool,
    *,
    config_dir: str | Path | None = None,
    config_ns: object | None = None,
) -> list[str]:
    """Enable or disable an installed `.esk-pack` and reload :data:`FIXTURE_CATALOG`."""
    safe_id = _validate_pack_id(pack_id)
    updated = _set_pack_disabled_flag(
        safe_id, not bool(enabled), config_dir=config_dir, config_ns=config_ns
    )
    from .fixtures_catalog import reload_fixture_catalog

    reload_fixture_catalog(config_dir=config_dir)
    return updated


def enabled_pack_dirs(
    *,
    config_dir: str | Path | None = None,
    disabled_ids: list[str] | set[str] | None = None,
) -> list[Path]:
    """Return install directories for all currently enabled `.esk-pack` packs."""
    return [
        meta.install_dir
        for meta in discover_installed_packs(
            config_dir=config_dir, disabled_ids=disabled_ids
        )
        if meta.enabled and meta.install_dir is not None
    ]
