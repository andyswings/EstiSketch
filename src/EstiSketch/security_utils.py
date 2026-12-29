"""Headless security helpers for path containment, bounded archives, XML, and URLs.

This module is strictly free of GTK/Cairo imports so it can be reused across
core I/O, add-on installation, MCP networking, and headless pytest suites.
"""

from __future__ import annotations

import ipaddress
import os
from pathlib import Path
import shutil
import tempfile
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile

DEFAULT_MAX_XML_BYTES: int = 50 * 1024 * 1024
DEFAULT_MAX_ZIP_ENTRIES: int = 2000
DEFAULT_MAX_ZIP_MEMBER_BYTES: int = 100 * 1024 * 1024
DEFAULT_MAX_ZIP_TOTAL_BYTES: int = 250 * 1024 * 1024
GLB_MAGIC: bytes = b"glTF"
_STREAM_CHUNK_BYTES: int = 65536


def ensure_path_within(
    candidate: Path | str,
    root: Path | str,
    *,
    allow_symlinks: bool = False,
) -> Path:
    """Resolve ``candidate`` and verify it remains strictly within ``root``.

    Args:
        candidate: Target path (relative to ``root`` or already joined/absolute).
        root: Trusted containment directory.
        allow_symlinks: When ``False``, reject any symlink component at or below ``root``.

    Returns:
        Canonical resolved ``Path`` inside ``root``.

    Raises:
        ValueError: If the path contains a disallowed symlink or escapes ``root``.
    """
    root_path = Path(root)
    cand_path = Path(candidate)
    if not cand_path.is_absolute():
        cand_path = root_path / cand_path

    if not allow_symlinks:
        probe = cand_path
        root_norm = os.path.normpath(str(root_path))
        while True:
            if probe.is_symlink():
                raise ValueError(f"Symlink path is not permitted: '{candidate}'")
            if os.path.normpath(str(probe)) == root_norm or probe.parent == probe:
                break
            probe = probe.parent

    root_res = root_path.resolve()
    cand_res = cand_path.resolve()
    if cand_res != root_res and root_res not in cand_res.parents:
        raise ValueError(f"Path escapes allowed directory '{root_res}': '{candidate}'")
    return cand_res


def is_zip_info_symlink(info: zipfile.ZipInfo) -> bool:
    """Return ``True`` when a ZIP entry encodes a POSIX symlink mode (`0120000`)."""
    return ((info.external_attr >> 16) & 0o170000) == 0o120000


def validate_zip_metadata(
    zf: zipfile.ZipFile,
    *,
    max_entries: int = DEFAULT_MAX_ZIP_ENTRIES,
    max_member_bytes: int = DEFAULT_MAX_ZIP_MEMBER_BYTES,
    max_total_bytes: int = DEFAULT_MAX_ZIP_TOTAL_BYTES,
    reject_symlinks: bool = True,
) -> None:
    """Pre-validate ZIP entry count, symlink entries, and declared uncompressed sizes.

    Raises:
        ValueError: If any archive safety limit is exceeded.
    """
    infos = zf.infolist()
    if len(infos) > max_entries:
        raise ValueError(
            f"Archive contains {len(infos)} entries, exceeding safety limit ({max_entries})."
        )
    declared_total = 0
    for info in infos:
        if reject_symlinks and is_zip_info_symlink(info):
            raise ValueError(f"Symlink entries are not permitted in archives: '{info.filename}'")
        if info.file_size < 0 or info.file_size > max_member_bytes:
            raise ValueError(
                f"Archive entry '{info.filename}' exceeds size limit ({max_member_bytes} bytes)."
            )
        declared_total += info.file_size
        if declared_total > max_total_bytes:
            raise ValueError(
                f"Archive uncompressed size exceeds safety limit ({max_total_bytes} bytes)."
            )


def read_zip_member_bounded(
    zf: zipfile.ZipFile,
    member: str | zipfile.ZipInfo,
    *,
    max_bytes: int = DEFAULT_MAX_ZIP_MEMBER_BYTES,
    running_total: list[int] | None = None,
    max_total_bytes: int = DEFAULT_MAX_ZIP_TOTAL_BYTES,
) -> bytes:
    """Read a ZIP member incrementally while enforcing per-member and cumulative byte caps."""
    name = member.filename if isinstance(member, zipfile.ZipInfo) else member
    chunks: list[bytes] = []
    member_total = 0
    with zf.open(member, "r") as fp:
        while True:
            chunk = fp.read(_STREAM_CHUNK_BYTES)
            if not chunk:
                break
            member_total += len(chunk)
            if member_total > max_bytes:
                raise ValueError(
                    f"Archive entry '{name}' exceeds size limit ({max_bytes} bytes)."
                )
            if running_total is not None:
                running_total[0] += len(chunk)
                if running_total[0] > max_total_bytes:
                    raise ValueError(
                        f"Archive uncompressed size exceeds safety limit ({max_total_bytes} bytes)."
                    )
            chunks.append(chunk)
    return b"".join(chunks)


def extract_zip_member_bounded(
    zf: zipfile.ZipFile,
    info: zipfile.ZipInfo,
    dest: Path,
    *,
    max_bytes: int = DEFAULT_MAX_ZIP_MEMBER_BYTES,
    running_total: list[int] | None = None,
    max_total_bytes: int = DEFAULT_MAX_ZIP_TOTAL_BYTES,
) -> None:
    """Stream a ZIP member directly to ``dest`` while enforcing byte caps."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    member_total = 0
    try:
        with zf.open(info, "r") as src_fp, open(dest, "wb") as dst_fp:
            while True:
                chunk = src_fp.read(_STREAM_CHUNK_BYTES)
                if not chunk:
                    break
                member_total += len(chunk)
                if member_total > max_bytes:
                    raise ValueError(
                        f"Archive entry '{info.filename}' exceeds size limit ({max_bytes} bytes)."
                    )
                if running_total is not None:
                    running_total[0] += len(chunk)
                    if running_total[0] > max_total_bytes:
                        raise ValueError(
                            "Archive uncompressed size exceeds safety limit "
                            f"({max_total_bytes} bytes)."
                        )
                dst_fp.write(chunk)
    except Exception:
        dest.unlink(missing_ok=True)
        raise


def copy_stream_bounded(
    src_fp: object,
    dst_path: Path,
    label: str,
    *,
    max_bytes: int = DEFAULT_MAX_ZIP_MEMBER_BYTES,
    running_total: list[int] | None = None,
    max_total_bytes: int = DEFAULT_MAX_ZIP_TOTAL_BYTES,
) -> None:
    """Copy a binary file-like object to ``dst_path`` with incremental size checks."""
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    member_total = 0
    read_fn = src_fp.read  # type: ignore[attr-defined]
    try:
        with open(dst_path, "wb") as dst_fp:
            while True:
                chunk = read_fn(_STREAM_CHUNK_BYTES)
                if not chunk:
                    break
                member_total += len(chunk)
                if member_total > max_bytes:
                    raise ValueError(
                        f"Archive entry '{label}' exceeds size limit ({max_bytes} bytes)."
                    )
                if running_total is not None:
                    running_total[0] += len(chunk)
                    if running_total[0] > max_total_bytes:
                        raise ValueError(
                            "Archive uncompressed size exceeds safety limit "
                            f"({max_total_bytes} bytes)."
                        )
                dst_fp.write(chunk)
    except Exception:
        dst_path.unlink(missing_ok=True)
        raise


def parse_xml_bytes_safe(
    raw: bytes,
    *,
    max_bytes: int = DEFAULT_MAX_XML_BYTES,
) -> ET.Element:
    """Parse XML bytes after rejecting oversize payloads and DTD/entity declarations."""
    if len(raw) > max_bytes:
        raise ValueError(f"XML payload exceeds safety limit ({max_bytes} bytes).")
    lowered = raw.lower()
    if b"<!doctype" in lowered or b"<!entity" in lowered:
        raise ValueError("XML DOCTYPE/ENTITY declarations are not permitted.")
    return ET.fromstring(raw)


def parse_xml_file_safe(
    filepath: str | Path,
    *,
    max_bytes: int = DEFAULT_MAX_XML_BYTES,
) -> ET.Element:
    """Read and parse an XML file safely with size and DTD/entity guards."""
    with open(filepath, "rb") as fh:
        raw = fh.read(max_bytes + 1)
    return parse_xml_bytes_safe(raw, max_bytes=max_bytes)


def validate_external_browser_url(url: str) -> str | None:
    """Return stripped ``url`` only when it is a safe ``http://`` or ``https://`` URL."""
    target = (url or "").strip()
    if not target or any(ch in target for ch in ("\r", "\n", "\x00")):
        return None
    parsed = urllib.parse.urlparse(target)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        return None
    return target


def is_private_or_loopback_host(hostname: str) -> bool:
    """Return ``True`` if ``hostname`` names localhost or a non-public IP literal."""
    host = (hostname or "").strip().lower().rstrip(".")
    if not host:
        return True
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        ip = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return False
    return any((
        ip.is_loopback,
        ip.is_private,
        ip.is_link_local,
        ip.is_multicast,
        ip.is_unspecified,
        ip.is_reserved,
    ))


def write_private_file(
    path: Path,
    data: str | bytes,
    *,
    dir_mode: int = 0o700,
    file_mode: int = 0o600,
) -> None:
    """Atomically write ``data`` to ``path`` with owner-only permissions on POSIX."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "posix":
        try:
            os.chmod(path.parent, dir_mode)
        except OSError:
            pass
    payload = data.encode("utf-8") if isinstance(data, str) else bytes(data)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.")
    try:
        if os.name == "posix":
            try:
                os.chmod(tmp_name, file_mode)
            except OSError:
                pass
        with os.fdopen(fd, "wb") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, path)
    except Exception:
        Path(tmp_name).unlink(missing_ok=True)
        raise


def remove_tree_if_exists(path: Path) -> None:
    """Best-effort removal of a temporary directory tree."""
    if path.exists():
        shutil.rmtree(path, ignore_errors=True)
