"""Headless unhandled-exception and native-fault logging for EstiSketch.

Captures uncaught Python exceptions via :data:`sys.excepthook` and
:data:`threading.excepthook`, plus previous-session native crashes via
:mod:`faulthandler`, scrubbing user home directories and writing logs under the
user config directory before invoking an optional UI callback.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import faulthandler
from pathlib import Path
import platform
import re
import sys
import threading
import traceback
from types import TracebackType
from typing import Callable, TextIO
import warnings

from .config import get_config_dir
from .version import __version__

CRASH_DIR_NAME = "crashes"
FAULT_LOG_NAME = "last_fault.log"
MAX_SAVED_CRASH_FILES = 20
MAX_LOG_CHARS = 32_000

_HOME_PATH_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"/home/[^/\s'\"]+"),
    re.compile(r"/Users/[^/\s'\"]+"),
    re.compile(r"[A-Za-z]:\\Users\\[^\\\s'\"]+"),
)


@dataclass(frozen=True)
class CrashReport:
    """Structured report for a captured crash or previous-session fault.

    Attributes:
        title: Concise single-line title suitable for issue trackers.
        summary: Scrubbed one-line exception or fault summary.
        traceback_text: Full scrubbed metadata header and traceback/fault log.
        log_path: Persisted crash log file on disk, or ``None`` if not saved.
        is_previous_session: ``True`` when loaded from ``last_fault.log`` at startup.
        timestamp_utc: ISO-8601 UTC timestamp string when the report was captured.
    """

    title: str
    summary: str
    traceback_text: str
    log_path: Path | None
    is_previous_session: bool
    timestamp_utc: str


def get_crash_dir(base_dir: Path | None = None) -> Path:
    """Return the directory where EstiSketch stores persisted crash logs."""
    root = base_dir if base_dir is not None else Path(get_config_dir())
    return root / CRASH_DIR_NAME


def get_fault_log_path(crash_dir: Path | None = None) -> Path:
    """Return the active-session ``faulthandler`` trace file path."""
    target_dir = crash_dir if crash_dir is not None else get_crash_dir()
    return target_dir / FAULT_LOG_NAME


def scrub_user_paths(text: str, home_dir: str | None = None) -> str:
    """Mask user home directory names in ``text`` to avoid leaking OS usernames."""
    if not text:
        return ""
    cleaned = text
    resolved_home = home_dir if home_dir is not None else str(Path.home())
    if resolved_home and resolved_home not in ("/", "\\"):
        cleaned = cleaned.replace(resolved_home, "~")
        cleaned = cleaned.replace(resolved_home.replace("\\", "/"), "~")
        cleaned = cleaned.replace(resolved_home.replace("/", "\\"), "~")
    for pattern in _HOME_PATH_PATTERNS:
        cleaned = pattern.sub("~", cleaned)
    return cleaned


def truncate_log_tail(text: str, max_chars: int = MAX_LOG_CHARS) -> str:
    """Keep the trailing ``max_chars`` characters of ``text`` if it exceeds the limit."""
    if max_chars <= 0 or len(text) <= max_chars:
        return text
    marker = "...(earlier output truncated)...\n"
    if max_chars <= len(marker):
        return text[-max_chars:]
    keep = max_chars - len(marker)
    return f"{marker}{text[-keep:]}"


def exception_fingerprint(
    exc_type: type[BaseException],
    exc_value: BaseException,
    exc_tb: TracebackType | None,
) -> str:
    """Build a deduplication key from exception class, message, and innermost frame."""
    filename = ""
    lineno = 0
    cur = exc_tb
    while cur is not None:
        filename = cur.tb_frame.f_code.co_filename
        lineno = cur.tb_lineno
        cur = cur.tb_next
    return f"{exc_type.__name__}|{exc_value}|{filename}:{lineno}"


def _prune_crash_logs(crash_dir: Path, keep_count: int = MAX_SAVED_CRASH_FILES) -> None:
    """Remove oldest ``crash_*.log`` / ``fault_*.log`` archives beyond ``keep_count``."""
    try:
        archives = [
            p
            for p in crash_dir.iterdir()
            if p.is_file() and p.suffix == ".log" and p.name != FAULT_LOG_NAME
        ]
        archives.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        for old_file in archives[max(0, keep_count):]:
            old_file.unlink(missing_ok=True)
    except OSError as exc:
        warnings.warn(f"Failed to prune old crash logs: {exc}", UserWarning, stacklevel=2)


def _format_header(timestamp_utc: str, *, thread_name: str = "") -> str:
    """Format standard EstiSketch version and runtime header lines."""
    header = [
        f"EstiSketch Version: {__version__}",
        f"Timestamp (UTC): {timestamp_utc}",
        f"Platform: {platform.platform()}",
        f"Python: {platform.python_version()}",
    ]
    if thread_name:
        header.append(f"Thread: {thread_name}")
    return "\n".join(header) + "\n\n"


def format_exception_report(
    exc_type: type[BaseException],
    exc_value: BaseException,
    exc_tb: TracebackType | None,
    *,
    crash_dir: Path | None = None,
    thread_name: str = "",
) -> CrashReport:
    """Build a scrubbed :class:`CrashReport` and optionally persist it under ``crash_dir``."""
    now = datetime.now(timezone.utc)
    timestamp_utc = now.isoformat()
    raw_msg = str(exc_value).strip().replace("\n", " ")
    raw_summary = f"{exc_type.__name__}: {raw_msg}" if raw_msg else exc_type.__name__
    summary = scrub_user_paths(raw_summary)[:500]
    title = f"Crash: {summary[:90]}"

    raw_tb = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
    header = _format_header(timestamp_utc, thread_name=thread_name)
    body_budget = max(256, MAX_LOG_CHARS - len(header))
    scrubbed_text = header + truncate_log_tail(
        scrub_user_paths(raw_tb),
        max_chars=body_budget,
    )

    saved_path: Path | None = None
    if crash_dir is not None:
        try:
            crash_dir.mkdir(parents=True, exist_ok=True)
            filename = f"crash_{now.strftime('%Y%m%d_%H%M%S_%f')}.log"
            candidate = crash_dir / filename
            candidate.write_text(scrubbed_text, encoding="utf-8")
            _prune_crash_logs(crash_dir)
            saved_path = candidate
        except OSError as exc:
            warnings.warn(f"Failed to write crash log: {exc}", UserWarning, stacklevel=2)

    return CrashReport(
        title=title,
        summary=summary,
        traceback_text=scrubbed_text,
        log_path=saved_path,
        is_previous_session=False,
        timestamp_utc=timestamp_utc,
    )


def read_pending_fault_log(crash_dir: Path | None = None) -> CrashReport | None:
    """Consume an uncleaned ``last_fault.log`` left by a hard crash, if present."""
    target_dir = crash_dir if crash_dir is not None else get_crash_dir()
    fault_path = get_fault_log_path(target_dir)
    if not fault_path.is_file():
        return None
    try:
        raw_text = fault_path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        warnings.warn(f"Failed to read fault log: {exc}", UserWarning, stacklevel=2)
        return None

    stripped = raw_text.strip()
    if not stripped:
        try:
            fault_path.unlink(missing_ok=True)
        except OSError:
            pass
        return None

    now = datetime.now(timezone.utc)
    timestamp_utc = now.isoformat()
    header = _format_header(timestamp_utc)
    body_budget = max(256, MAX_LOG_CHARS - len(header))
    scrubbed = header + truncate_log_tail(
        scrub_user_paths(stripped),
        max_chars=body_budget,
    )

    archived_path: Path | None = None
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        archive = target_dir / f"fault_{now.strftime('%Y%m%d_%H%M%S')}.log"
        archive.write_text(scrubbed, encoding="utf-8")
        archived_path = archive
        _prune_crash_logs(target_dir)
    except OSError as exc:
        warnings.warn(f"Failed to archive fault log: {exc}", UserWarning, stacklevel=2)

    try:
        fault_path.unlink(missing_ok=True)
    except OSError:
        pass

    return CrashReport(
        title="Crash: Native fault (previous session)",
        summary="EstiSketch terminated unexpectedly in the previous session.",
        traceback_text=scrubbed,
        log_path=archived_path,
        is_previous_session=True,
        timestamp_utc=timestamp_utc,
    )


class CrashHandler:
    """Global exception and native fault hook manager with re-entrancy & dedup guards."""

    def __init__(
        self,
        on_crash: Callable[[CrashReport], None] | None = None,
        *,
        crash_dir: Path | None = None,
        enable_faulthandler: bool = True,
    ) -> None:
        self._on_crash = on_crash
        self.crash_dir = crash_dir if crash_dir is not None else get_crash_dir()
        self.enable_faulthandler = enable_faulthandler
        self._lock = threading.Lock()
        self._in_hook = False
        self._seen_fingerprints: set[str] = set()
        self._installed = False
        self._prev_excepthook: (
            Callable[[type[BaseException], BaseException, TracebackType | None], object] | None
        ) = None
        self._prev_threading_hook: Callable[[threading.ExceptHookArgs], object] | None = None
        self._fault_file: TextIO | None = None

    def set_callback(self, on_crash: Callable[[CrashReport], None] | None) -> None:
        """Update the callback invoked on captured Python exceptions."""
        self._on_crash = on_crash

    def install(self) -> CrashReport | None:
        """Read any pending prior fault log, enable ``faulthandler``, and install hooks."""
        pending = read_pending_fault_log(self.crash_dir)
        if self._installed:
            return pending

        if self.enable_faulthandler:
            try:
                self.crash_dir.mkdir(parents=True, exist_ok=True)
                fault_path = get_fault_log_path(self.crash_dir)
                self._fault_file = open(fault_path, "w", encoding="utf-8")
                faulthandler.enable(file=self._fault_file, all_threads=True)
            except (OSError, RuntimeError, ValueError) as exc:
                warnings.warn(
                    f"Could not enable native faulthandler log: {exc}",
                    UserWarning,
                    stacklevel=2,
                )
                if self._fault_file is not None:
                    try:
                        self._fault_file.close()
                    except OSError:
                        pass
                    self._fault_file = None

        self._prev_excepthook = sys.excepthook
        self._prev_threading_hook = threading.excepthook
        sys.excepthook = self._on_sys_excepthook
        threading.excepthook = self._on_threading_excepthook
        self._installed = True
        return pending

    def uninstall(self, *, clean_exit: bool = False) -> None:
        """Restore previous hooks, close the fault log, and optionally remove clean fault file."""
        if self._installed:
            if self._prev_excepthook is not None:
                sys.excepthook = self._prev_excepthook
            if self._prev_threading_hook is not None:
                threading.excepthook = self._prev_threading_hook
            self._prev_excepthook = None
            self._prev_threading_hook = None
            self._installed = False

        if self._fault_file is not None:
            try:
                faulthandler.disable()
            except (RuntimeError, ValueError):
                pass
            try:
                self._fault_file.close()
            except OSError:
                pass
            self._fault_file = None
            if clean_exit:
                try:
                    get_fault_log_path(self.crash_dir).unlink(missing_ok=True)
                except OSError:
                    pass

    def _on_sys_excepthook(
        self,
        exc_type: type[BaseException],
        exc_value: BaseException,
        exc_tb: TracebackType | None,
    ) -> None:
        if self._prev_excepthook is not None:
            self._prev_excepthook(exc_type, exc_value, exc_tb)
        if issubclass(exc_type, (KeyboardInterrupt, SystemExit)):
            return
        self._handle_exception(exc_type, exc_value, exc_tb)

    def _on_threading_excepthook(self, args: threading.ExceptHookArgs) -> None:
        if self._prev_threading_hook is not None:
            self._prev_threading_hook(args)
        if args.exc_value is None or issubclass(args.exc_type, (KeyboardInterrupt, SystemExit)):
            return
        thread_name = args.thread.name if args.thread is not None else "BackgroundThread"
        self._handle_exception(
            args.exc_type,
            args.exc_value,
            args.exc_traceback,
            thread_name=thread_name,
        )

    def _handle_exception(
        self,
        exc_type: type[BaseException],
        exc_value: BaseException,
        exc_tb: TracebackType | None,
        *,
        thread_name: str = "",
    ) -> None:
        fp = exception_fingerprint(exc_type, exc_value, exc_tb)
        with self._lock:
            if self._in_hook or fp in self._seen_fingerprints:
                return
            self._in_hook = True
            self._seen_fingerprints.add(fp)

        try:
            report = format_exception_report(
                exc_type,
                exc_value,
                exc_tb,
                crash_dir=self.crash_dir,
                thread_name=thread_name,
            )
            cb = self._on_crash
            if cb is not None:
                try:
                    cb(report)
                except Exception as cb_exc:
                    if sys.__stderr__ is not None:
                        sys.__stderr__.write(f"EstiSketch crash callback failed: {cb_exc}\n")
        except Exception as err:
            if sys.__stderr__ is not None:
                sys.__stderr__.write(f"EstiSketch crash handler failed: {err}\n")
        finally:
            with self._lock:
                self._in_hook = False
