"""Headless same-major Pro license discovery and upgrade migration helpers."""

from __future__ import annotations

import base64
from collections.abc import Sequence
from dataclasses import dataclass
import json
import os
from pathlib import Path

from .config import get_config_dir
from .update_checker import parse_version
from .version import __version__


@dataclass(frozen=True)
class ProLicenseMetadata:
    """Structural metadata extracted from an ``ESPRO1.<payload>.<sig>`` token.

    This parser is strictly for upgrade migration decisions and UI messaging;
    cryptographic Ed25519 signature verification stays in ``estisketch-pro``.
    """

    license_id: str
    tier: str
    major_version: int | None
    holder: str


@dataclass(frozen=True)
class LicenseMigrationResult:
    """Result of checking and migrating a local EstiSketch Pro license key."""

    status: str  # "already_present", "migrated", "skipped_major_mismatch", "not_found", "error"
    source_path: Path | None
    target_path: Path
    license_major: int | None
    app_major: int
    message: str


def major_version_of(version_str: str) -> int:
    """Return the integer major version component from a release version string."""
    core, _rank, _num = parse_version(version_str)
    return int(core[0])


def parse_espro_license_metadata(key_text: str) -> ProLicenseMetadata | None:
    """Decode structural JSON metadata from a stored ``ESPRO1`` license key.

    Returns ``None`` if the token does not match the 3-segment ``ESPRO1.<b64>.<b64>``
    envelope or if ``major_version`` has an invalid non-integer type.
    """
    cleaned = "".join((key_text or "").split())
    parts = cleaned.split(".")
    if len(parts) != 3 or parts[0] != "ESPRO1" or not parts[1] or not parts[2]:
        return None
    try:
        padded = parts[1] + ("=" * ((4 - (len(parts[1]) % 4)) % 4))
        raw_json = base64.urlsafe_b64decode(padded.encode("ascii"))
        payload = json.loads(raw_json.decode("utf-8"))
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict):
        return None

    raw_mv = payload.get("major_version")
    major_version: int | None
    if raw_mv is None:
        major_version = None
    elif isinstance(raw_mv, bool) or not isinstance(raw_mv, int) or raw_mv <= 0:
        return None
    else:
        major_version = int(raw_mv)

    return ProLicenseMetadata(
        license_id=str(payload.get("license_id") or "").strip(),
        tier=str(payload.get("tier") or "pro").strip(),
        major_version=major_version,
        holder=str(payload.get("holder") or "").strip(),
    )


def is_license_compatible_with_major(meta: ProLicenseMetadata, target_major: int) -> bool:
    """Return ``True`` when a Pro license covers ``target_major``."""
    return meta.major_version is None or meta.major_version == target_major


def default_pro_license_path(
    *,
    xdg_config_home: str | Path | None = None,
    home_dir: str | Path | None = None,
) -> Path:
    """Return the canonical ``estisketch_pro/license.key`` path used by ``estisketch-pro``."""
    if xdg_config_home is not None and str(xdg_config_home).strip():
        cfg_root = Path(xdg_config_home)
    else:
        env_xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
        if env_xdg:
            cfg_root = Path(env_xdg)
        else:
            home = Path(home_dir) if home_dir is not None else Path.home()
            cfg_root = home / ".config"
    return cfg_root / "estisketch_pro" / "license.key"


def backup_pro_license_path(
    major_version: int,
    config_dir: str | Path | None = None,
) -> Path:
    """Return the EstiSketch per-major Pro license backup path under ``get_config_dir()``."""
    base = Path(config_dir) if config_dir is not None else Path(get_config_dir())
    return base / "estisketch_pro" / f"license_v{int(major_version)}.key"


def candidate_legacy_license_paths(
    target_major: int,
    *,
    config_dir: str | Path | None = None,
    home_dir: str | Path | None = None,
    extra_roots: Sequence[Path] = (),
) -> list[Path]:
    """Return ordered, deduplicated legacy or cross-package candidate ``license.key`` paths."""
    cfg_dir = Path(config_dir) if config_dir is not None else Path(get_config_dir())
    home = Path(home_dir) if home_dir is not None else Path.home()

    candidates: list[Path] = [
        backup_pro_license_path(target_major, cfg_dir),
        cfg_dir / "estisketch_pro" / "license.key",
        cfg_dir / "license.key",
        home / ".config" / "estisketch_pro" / "license.key",
    ]
    for root in extra_roots:
        rpath = Path(root)
        candidates.append(rpath / "estisketch_pro" / "license.key")
        candidates.append(rpath / "license.key")

    deduped: list[Path] = []
    seen: set[str] = set()
    for cand in candidates:
        norm = os.path.normcase(os.path.abspath(str(cand)))
        if norm not in seen:
            seen.add(norm)
            deduped.append(cand)
    return deduped


def _write_license_file(path: Path, raw_key: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    normalized = "".join(raw_key.split()) + "\n"
    path.write_text(normalized, encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _sync_backup_copy(key_text: str, major: int, config_dir: str | Path | None) -> None:
    backup = backup_pro_license_path(major, config_dir)
    normalized = "".join(key_text.split()) + "\n"
    if backup.is_file():
        try:
            existing = backup.read_text(encoding="utf-8", errors="replace")
            if "".join(existing.split()) + "\n" == normalized:
                return
        except OSError:
            pass
    _write_license_file(backup, key_text)


def migrate_pro_license_for_version(
    app_version: str = __version__,
    *,
    target_path: Path | None = None,
    config_dir: str | Path | None = None,
    home_dir: str | Path | None = None,
    extra_roots: Sequence[Path] = (),
) -> LicenseMigrationResult:
    """Carry over an activated Pro license when upgrading within the same major version.

    - Same-major licenses found in per-major backups or legacy/cross-package paths are
      copied into ``target_path`` (unless already present) and backed up by major version.
    - Licenses scoped to a different major version are never migrated across major
      upgrades (their original major backup is preserved for rollback).
    """
    app_major = major_version_of(app_version)
    dest = target_path if target_path is not None else default_pro_license_path(home_dir=home_dir)

    if dest.is_file():
        try:
            raw_dest = dest.read_text(encoding="utf-8", errors="replace").strip()
        except OSError as exc:
            return LicenseMigrationResult(
                status="error",
                source_path=dest,
                target_path=dest,
                license_major=None,
                app_major=app_major,
                message=f"Could not read existing Pro license: {exc}",
            )
        if raw_dest:
            meta = parse_espro_license_metadata(raw_dest)
            if meta is not None:
                if is_license_compatible_with_major(meta, app_major):
                    backup_major = (
                        meta.major_version
                        if meta.major_version is not None
                        else app_major
                    )
                    try:
                        _sync_backup_copy(raw_dest, backup_major, config_dir)
                    except OSError:
                        pass
                    return LicenseMigrationResult(
                        status="already_present",
                        source_path=dest,
                        target_path=dest,
                        license_major=meta.major_version,
                        app_major=app_major,
                        message="Pro license already active for current major version.",
                    )
                if meta.major_version is not None:
                    try:
                        _sync_backup_copy(raw_dest, meta.major_version, config_dir)
                    except OSError:
                        pass
                return LicenseMigrationResult(
                    status="skipped_major_mismatch",
                    source_path=dest,
                    target_path=dest,
                    license_major=meta.major_version,
                    app_major=app_major,
                    message=(
                        f"Existing Pro license is for v{meta.major_version}.x and was not "
                        f"migrated to v{app_major}.x."
                    ),
                )

    dest_norm = os.path.normcase(os.path.abspath(str(dest)))
    saw_mismatch_major: int | None = None
    saw_mismatch_src: Path | None = None

    for cand in candidate_legacy_license_paths(
        app_major,
        config_dir=config_dir,
        home_dir=home_dir,
        extra_roots=extra_roots,
    ):
        cand_norm = os.path.normcase(os.path.abspath(str(cand)))
        if cand_norm == dest_norm or not cand.is_file():
            continue
        try:
            raw_cand = cand.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            continue
        if not raw_cand:
            continue
        meta = parse_espro_license_metadata(raw_cand)
        if meta is None:
            continue
        if is_license_compatible_with_major(meta, app_major):
            try:
                _write_license_file(dest, raw_cand)
                backup_major = meta.major_version if meta.major_version is not None else app_major
                _sync_backup_copy(raw_cand, backup_major, config_dir)
            except OSError as exc:
                return LicenseMigrationResult(
                    status="error",
                    source_path=cand,
                    target_path=dest,
                    license_major=meta.major_version,
                    app_major=app_major,
                    message=f"Failed writing migrated Pro license: {exc}",
                )
            return LicenseMigrationResult(
                status="migrated",
                source_path=cand,
                target_path=dest,
                license_major=meta.major_version,
                app_major=app_major,
                message=f"Migrated v{app_major}.x Pro license from {cand}.",
            )
        if saw_mismatch_major is None:
            saw_mismatch_major = meta.major_version
            saw_mismatch_src = cand

    if saw_mismatch_major is not None:
        return LicenseMigrationResult(
            status="skipped_major_mismatch",
            source_path=saw_mismatch_src,
            target_path=dest,
            license_major=saw_mismatch_major,
            app_major=app_major,
            message=(
                f"Pro license for v{saw_mismatch_major}.x is not valid for EstiSketch "
                f"v{app_major}.x and was skipped."
            ),
        )

    return LicenseMigrationResult(
        status="not_found",
        source_path=None,
        target_path=dest,
        license_major=None,
        app_major=app_major,
        message="No saved Pro license found.",
    )


def detect_active_pro_license_for_major(
    app_major: int,
    *,
    license_path: Path | None = None,
    config_dir: str | Path | None = None,
    home_dir: str | Path | None = None,
) -> ProLicenseMetadata | None:
    """Return metadata if a Pro license compatible with ``app_major`` is present on disk."""
    primary = license_path if license_path is not None else default_pro_license_path(
        home_dir=home_dir
    )
    backup = backup_pro_license_path(app_major, config_dir)
    for cand in (primary, backup):
        if not cand.is_file():
            continue
        try:
            raw = cand.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            continue
        if not raw:
            continue
        meta = parse_espro_license_metadata(raw)
        if meta is not None and is_license_compatible_with_major(meta, app_major):
            return meta
    return None
