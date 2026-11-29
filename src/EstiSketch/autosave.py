"""Headless auto-save, rolling project backups, and crash-recovery helpers.

Stores periodic per-session ``.esk`` recovery snapshots and JSON metadata under
the per-user config directory, and creates rolling timestamped backups prior
to overwriting saved project files. Strictly free of GTK/Cairo dependencies.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
from typing import Sequence
import uuid

from . import config as app_config
from . import esk_archive
from .version import __version__

_RECOVERY_PREFIX = "recovery_"
_RECOVERY_META_VERSION = 1


@dataclass(frozen=True)
class RecoveryEntry:
    """Represents one recoverable auto-saved session discovered on disk."""

    session_id: str
    snapshot_path: Path
    metadata_path: Path | None
    source_filepath: str
    project_name: str
    saved_utc: str
    pid: int | None
    size_bytes: int


def is_pid_running(pid: int) -> bool:
    """Return True if a process with ``pid`` currently appears to be alive."""
    if pid <= 0:
        return False
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            process_query_limited = 0x1000
            still_active = 259
            kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
            handle = kernel32.OpenProcess(process_query_limited, False, int(pid))
            if not handle:
                return False
            try:
                exit_code = wintypes.DWORD()
                if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                    return False
                return int(exit_code.value) == still_active
            finally:
                kernel32.CloseHandle(handle)
        except (AttributeError, OSError, ValueError):
            return False

    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _parse_iso_timestamp(value: str) -> float:
    """Parse an ISO-8601 timestamp string into POSIX seconds, or ``0.0``."""
    if not value:
        return 0.0
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except ValueError:
        return 0.0


def _unlink_if_exists(path: Path | None) -> None:
    if path is None:
        return
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


class AutoSaveManager:
    """Manages session auto-save recovery snapshots and rolling file backups."""

    def __init__(
        self,
        session_id: str | None = None,
        autosave_dir: str | Path | None = None,
        backups_dir: str | Path | None = None,
        pid: int | None = None,
    ) -> None:
        self.pid: int = os.getpid() if pid is None else int(pid)
        self.session_id: str = session_id or f"{self.pid}_{uuid.uuid4().hex[:8]}"
        self.autosave_dir: Path = (
            Path(autosave_dir)
            if autosave_dir is not None
            else app_config.get_autosave_dir()
        )
        self.backups_dir: Path = (
            Path(backups_dir)
            if backups_dir is not None
            else app_config.get_backups_dir()
        )

    @property
    def session_snapshot_path(self) -> Path:
        """Path to this session's `.esk` recovery snapshot file."""
        return self.autosave_dir / f"{_RECOVERY_PREFIX}{self.session_id}.esk"

    @property
    def session_metadata_path(self) -> Path:
        """Path to this session's JSON recovery metadata sidecar file."""
        return self.autosave_dir / f"{_RECOVERY_PREFIX}{self.session_id}.json"

    def write_autosave(
        self,
        canvas: object,
        window_width: int,
        window_height: int,
        source_filepath: str = "",
    ) -> RecoveryEntry:
        """Write an atomic `.esk` snapshot and JSON metadata for the active session."""
        self.autosave_dir.mkdir(parents=True, exist_ok=True)
        snap_path = self.session_snapshot_path
        meta_path = self.session_metadata_path

        esk_archive.save_esk_project(
            canvas,
            int(window_width),
            int(window_height),
            snap_path,
        )

        saved_utc = datetime.now(timezone.utc).isoformat()
        clean_source = str(source_filepath or "")
        project_name = Path(clean_source).name if clean_source else "Untitled Project"
        payload = {
            "version": _RECOVERY_META_VERSION,
            "session_id": self.session_id,
            "pid": self.pid,
            "source_filepath": clean_source,
            "project_name": project_name,
            "saved_utc": saved_utc,
            "snapshot_file": snap_path.name,
            "app_version": __version__,
        }
        tmp_meta = meta_path.with_suffix(".json.tmp")
        tmp_meta.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
        tmp_meta.replace(meta_path)

        size_bytes = snap_path.stat().st_size if snap_path.is_file() else 0
        return RecoveryEntry(
            session_id=self.session_id,
            snapshot_path=snap_path,
            metadata_path=meta_path,
            source_filepath=clean_source,
            project_name=project_name,
            saved_utc=saved_utc,
            pid=self.pid,
            size_bytes=size_bytes,
        )

    def clear_session_autosave(self) -> None:
        """Remove the recovery snapshot and metadata belonging to this session."""
        _unlink_if_exists(self.session_snapshot_path)
        _unlink_if_exists(self.session_metadata_path)

    def _entry_from_metadata(self, meta_path: Path) -> RecoveryEntry | None:
        try:
            raw = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        if not isinstance(raw, dict):
            return None

        session_id = str(raw.get("session_id") or "").strip()
        if not session_id and meta_path.stem.startswith(_RECOVERY_PREFIX):
            session_id = meta_path.stem[len(_RECOVERY_PREFIX):]
        if not session_id:
            return None

        snap_name = str(raw.get("snapshot_file") or f"{_RECOVERY_PREFIX}{session_id}.esk")
        snap_path = self.autosave_dir / Path(snap_name).name
        if not esk_archive.is_esk_archive(snap_path):
            return None

        pid_raw = raw.get("pid")
        pid_val: int | None
        try:
            pid_val = int(pid_raw) if pid_raw is not None else None
        except (TypeError, ValueError):
            pid_val = None

        source_filepath = str(raw.get("source_filepath") or "")
        project_name = str(
            raw.get("project_name") or (
                Path(source_filepath).name if source_filepath else "Untitled Project"
            )
        )
        saved_utc = str(raw.get("saved_utc") or "")
        if not saved_utc:
            mtime = snap_path.stat().st_mtime
            saved_utc = datetime.fromtimestamp(mtime, tz=timezone.utc).isoformat()
        size_bytes = snap_path.stat().st_size

        return RecoveryEntry(
            session_id=session_id,
            snapshot_path=snap_path,
            metadata_path=meta_path,
            source_filepath=source_filepath,
            project_name=project_name,
            saved_utc=saved_utc,
            pid=pid_val,
            size_bytes=size_bytes,
        )

    def _entry_from_orphan_snapshot(self, snap_path: Path) -> RecoveryEntry | None:
        if not esk_archive.is_esk_archive(snap_path):
            return None
        stem = snap_path.stem
        session_id = stem[len(_RECOVERY_PREFIX):] if stem.startswith(_RECOVERY_PREFIX) else stem
        stat = snap_path.stat()
        saved_utc = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()
        return RecoveryEntry(
            session_id=session_id,
            snapshot_path=snap_path,
            metadata_path=None,
            source_filepath="",
            project_name="Untitled Project",
            saved_utc=saved_utc,
            pid=None,
            size_bytes=stat.st_size,
        )

    def find_recoverable_sessions(
        self,
        *,
        exclude_current_session: bool = True,
        ignore_live_pids: bool = True,
    ) -> list[RecoveryEntry]:
        """Discover valid recoverable snapshots sorted newest-first."""
        if not self.autosave_dir.is_dir():
            return []

        entries: list[RecoveryEntry] = []
        claimed_snapshots: set[Path] = set()

        for meta_path in sorted(self.autosave_dir.glob(f"{_RECOVERY_PREFIX}*.json")):
            entry = self._entry_from_metadata(meta_path)
            if entry is None:
                continue
            claimed_snapshots.add(entry.snapshot_path.resolve())
            if exclude_current_session and entry.session_id == self.session_id:
                continue
            if ignore_live_pids and entry.pid is not None:
                if is_pid_running(entry.pid):
                    continue
            entries.append(entry)

        for snap_path in sorted(self.autosave_dir.glob(f"{_RECOVERY_PREFIX}*.esk")):
            if snap_path.resolve() in claimed_snapshots:
                continue
            entry = self._entry_from_orphan_snapshot(snap_path)
            if entry is None:
                continue
            if exclude_current_session and entry.session_id == self.session_id:
                continue
            entries.append(entry)

        def _entry_sort_key(entry: RecoveryEntry) -> float:
            ts = _parse_iso_timestamp(entry.saved_utc)
            if ts > 0.0:
                return ts
            return entry.snapshot_path.stat().st_mtime if entry.snapshot_path.exists() else 0.0

        entries.sort(key=_entry_sort_key, reverse=True)
        return entries

    def discard_recovery_entry(self, entry: RecoveryEntry) -> None:
        """Delete one recovery snapshot and its metadata sidecar."""
        _unlink_if_exists(entry.snapshot_path)
        _unlink_if_exists(entry.metadata_path)

    def discard_all_recovery_entries(self, entries: Sequence[RecoveryEntry]) -> None:
        """Delete every recovery entry in ``entries``."""
        for entry in entries:
            self.discard_recovery_entry(entry)

    def project_backup_dir(self, project_filepath: str | Path) -> Path:
        """Return a collision-free rolling backup directory for ``project_filepath``."""
        resolved = str(Path(project_filepath).expanduser().resolve())
        digest = hashlib.sha1(resolved.encode("utf-8")).hexdigest()[:8]
        stem = Path(project_filepath).stem
        safe_stem = "".join(
            ch if (ch.isalnum() or ch in ("-", "_")) else "_" for ch in stem
        ).strip("_") or "project"
        return self.backups_dir / f"{safe_stem}_{digest}"

    def list_project_backups(self, project_filepath: str | Path) -> list[Path]:
        """Return existing rolling backup files for ``project_filepath`` newest-first."""
        backup_dir = self.project_backup_dir(project_filepath)
        if not backup_dir.is_dir():
            return []
        files = [p for p in backup_dir.iterdir() if p.is_file()]
        files.sort(key=lambda p: (p.stat().st_mtime_ns, p.name), reverse=True)
        return files

    def create_rolling_backup(
        self,
        project_filepath: str | Path,
        max_backups: int = 5,
    ) -> Path | None:
        """Copy an existing saved project file into rolling backups and prune old copies."""
        src = Path(project_filepath)
        if not src.is_file():
            return None

        backup_dir = self.project_backup_dir(src)
        backup_dir.mkdir(parents=True, exist_ok=True)

        now = datetime.now(timezone.utc)
        stamp = now.strftime("%Y%m%d_%H%M%S")
        ext = src.suffix or ".esk"
        dest = backup_dir / f"{src.stem}_{stamp}_{now.microsecond:06d}{ext}"
        counter = 1
        while dest.exists():
            dest = backup_dir / f"{src.stem}_{stamp}_{now.microsecond:06d}_{counter}{ext}"
            counter += 1

        shutil.copy2(src, dest)

        limit = max(1, int(max_backups))
        existing = self.list_project_backups(src)
        for stale in existing[limit:]:
            _unlink_if_exists(stale)

        return dest
