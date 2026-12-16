"""Headless update checking and upgrade metadata helpers for EstiSketch."""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
import re
import sys
from typing import Callable
import urllib.error
import urllib.parse
import urllib.request

from .version import DOWNLOAD_PAGE_URL, RELEASES_API_URL, RELEASES_PAGE_URL, __version__

_PRERELEASE_RANKS: dict[str, int] = {
    "dev": 0,
    "a": 1,
    "alpha": 1,
    "b": 2,
    "beta": 2,
    "rc": 3,
}

_VERSION_RE = re.compile(
    r"^[vV]?(?P<core>\d+(?:\.\d+)*)"
    r"(?:[-._]?(?P<pre_tag>dev|alpha|beta|rc|a|b)[-_.]?(?P<pre_num>\d*))?"
    r"(?:\+.*)?$"
)


@dataclass(frozen=True)
class ReleaseInfo:
    """Metadata describing an upstream GitHub release."""

    version: str
    tag_name: str
    name: str
    release_url: str
    download_url: str
    published_at: str
    summary: str


@dataclass(frozen=True)
class UpdateCheckResult:
    """Outcome returned by :func:`check_for_update`."""

    current_version: str
    latest: ReleaseInfo | None
    update_available: bool
    error: str | None = None


def parse_version(raw: str) -> tuple[tuple[int, ...], int, int]:
    """Parse a SemVer/PEP-440 version string into a comparable tuple.

    Pre-releases (e.g., ``1.0.4-beta``, ``1.0.4rc1``) sort strictly lower than the
    matching final release ``1.0.4``.

    Args:
        raw: Version or tag string (with optional leading ``v``/``V``).

    Returns:
        Tuple ``(numeric_parts, prerelease_rank, prerelease_number)``.
    """
    text = str(raw or "").strip()
    if not text:
        raise ValueError("Version string cannot be empty")
    match = _VERSION_RE.match(text)
    if match is None:
        raise ValueError(f"Unrecognized version format: {raw!r}")

    core_parts = [int(part) for part in match.group("core").split(".")]
    while len(core_parts) < 3:
        core_parts.append(0)

    pre_tag = (match.group("pre_tag") or "").lower()
    if pre_tag:
        rank = _PRERELEASE_RANKS.get(pre_tag, 0)
        pre_num_raw = match.group("pre_num") or "0"
        pre_num = int(pre_num_raw)
    else:
        rank = 4
        pre_num = 0
    return (tuple(core_parts), rank, pre_num)


def is_newer_version(candidate: str, current: str) -> bool:
    """Return ``True`` when ``candidate`` represents a strictly newer release than ``current``."""
    try:
        return parse_version(candidate) > parse_version(current)
    except ValueError:
        return False


def is_same_major_version(candidate: str, current: str) -> bool:
    """Return ``True`` when both versions parse and share the same major release number."""
    try:
        return parse_version(candidate)[0][0] == parse_version(current)[0][0]
    except ValueError:
        return False


def _validate_https_url(url: str, fallback: str) -> str:
    candidate = str(url or "").strip()
    if not candidate:
        return fallback
    parsed = urllib.parse.urlparse(candidate)
    if parsed.scheme.lower() == "https" and parsed.netloc:
        return candidate
    return fallback


def _summarize_release_notes(body: str, max_chars: int = 420) -> str:
    """Convert raw release markdown into a concise plain-text summary."""
    lines: list[str] = []
    for raw_line in str(body or "").splitlines():
        cleaned = raw_line.strip()
        if not cleaned:
            continue
        cleaned = re.sub(r"^#{1,6}\s*", "", cleaned)
        cleaned = re.sub(r"\*\*([^*]+)\*\*", r"\1", cleaned)
        cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
        cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
        lines.append(cleaned)
        if sum(len(ln) + 1 for ln in lines) >= max_chars:
            break
    joined = "\n".join(lines).strip()
    if len(joined) > max_chars:
        return joined[: max_chars - 3].rstrip() + "..."
    return joined


def parse_github_release_payload(
    payload: dict[str, object],
    *,
    include_prereleases: bool = False,
) -> ReleaseInfo | None:
    """Parse a GitHub ``/releases/latest`` JSON mapping into :class:`ReleaseInfo`."""
    if not isinstance(payload, dict):
        return None
    if bool(payload.get("draft")):
        return None
    if bool(payload.get("prerelease")) and not include_prereleases:
        return None

    tag_name = str(payload.get("tag_name") or "").strip()
    if not tag_name:
        return None
    normalized_ver = tag_name.lstrip("vV").strip()
    parse_version(normalized_ver)

    name = str(payload.get("name") or "").strip() or f"EstiSketch {normalized_ver}"
    release_url = _validate_https_url(
        str(payload.get("html_url") or ""),
        RELEASES_PAGE_URL,
    )
    download_url = _validate_https_url(DOWNLOAD_PAGE_URL, release_url)
    published_at = str(payload.get("published_at") or "").strip()
    summary = _summarize_release_notes(str(payload.get("body") or ""))

    return ReleaseInfo(
        version=normalized_ver,
        tag_name=tag_name,
        name=name,
        release_url=release_url,
        download_url=download_url,
        published_at=published_at,
        summary=summary,
    )


def check_for_update(
    current_version: str = __version__,
    *,
    api_url: str = RELEASES_API_URL,
    timeout_sec: float = 5.0,
    opener: Callable[[urllib.request.Request, float], object] | None = None,
) -> UpdateCheckResult:
    """Query GitHub Releases for a newer EstiSketch version cleanly without raising.

    Args:
        current_version: Running EstiSketch version string (e.g., ``"1.0.3"``).
        api_url: HTTPS endpoint returning a GitHub Release JSON payload.
        timeout_sec: Socket timeout in seconds (`> 0`).
        opener: Optional URL opener callable ``(request, timeout_sec) -> response``
            returning a context-managed object with ``.read() -> bytes`` for tests.

    Returns:
        :class:`UpdateCheckResult` describing release availability or check error.
    """
    disabled_flag = os.environ.get("ESTISKETCH_DISABLE_UPDATE_CHECK", "").strip().lower()
    if opener is None and disabled_flag in ("1", "true", "yes"):
        return UpdateCheckResult(
            current_version=current_version,
            latest=None,
            update_available=False,
            error=None,
        )

    parsed_api = urllib.parse.urlparse(api_url)
    if parsed_api.scheme.lower() != "https" or not parsed_api.netloc:
        return UpdateCheckResult(
            current_version=current_version,
            latest=None,
            update_available=False,
            error=f"Invalid update check URL: {api_url}",
        )

    req = urllib.request.Request(
        api_url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"EstiSketch/{current_version}",
        },
        method="GET",
    )

    try:
        fetch = opener if opener is not None else _default_url_open
        resp = fetch(req, timeout_sec)
        with resp:  # type: ignore[attr-defined]
            raw_bytes = resp.read()  # type: ignore[attr-defined]
        payload = json.loads(raw_bytes.decode("utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("Unexpected non-object JSON payload from release API")
        latest = parse_github_release_payload(payload)
    except (
        urllib.error.URLError,
        TimeoutError,
        OSError,
        ValueError,
        json.JSONDecodeError,
    ) as exc:
        return UpdateCheckResult(
            current_version=current_version,
            latest=None,
            update_available=False,
            error=str(exc),
        )

    if latest is None:
        return UpdateCheckResult(
            current_version=current_version,
            latest=None,
            update_available=False,
            error=None,
        )

    available = is_newer_version(latest.version, current_version)
    return UpdateCheckResult(
        current_version=current_version,
        latest=latest,
        update_available=available,
        error=None,
    )


def _default_url_open(request: urllib.request.Request, timeout_sec: float) -> object:
    return urllib.request.urlopen(request, timeout=timeout_sec)


def should_notify_update(result: UpdateCheckResult, skipped_version: str = "") -> bool:
    """Return ``True`` if ``result`` has an unskipped update available."""
    if not result.update_available or result.latest is None:
        return False
    skipped = str(skipped_version or "").strip()
    if not skipped:
        return True
    try:
        return parse_version(result.latest.version) != parse_version(skipped)
    except ValueError:
        return result.latest.version != skipped


def detect_package_format() -> str:
    """Identify the active runtime packaging format for tailored upgrade guidance."""
    if os.environ.get("APPIMAGE"):
        return "appimage"
    if os.environ.get("FLATPAK_ID"):
        return "flatpak"
    if os.environ.get("SNAP"):
        return "snap"
    if sys.platform == "win32":
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    return "linux"


def upgrade_guidance_text(
    package_format: str | None = None,
    *,
    current_version: str = "",
    target_version: str = "",
    has_pro_license: bool = False,
) -> str:
    """Return user guidance explaining how installing the new release handles replacement."""
    fmt = package_format if package_format is not None else detect_package_format()
    if fmt == "appimage":
        base = (
            "Download the new self-contained AppImage (or .deb) from estisketch.com "
            "or GitHub Releases. Saved projects and settings are preserved."
        )
    elif fmt in ("flatpak", "snap"):
        base = (
            "Updating via your package store or downloading the latest installer replaces "
            "this version while preserving your saved projects and settings."
        )
    else:
        base = (
            "Running the new installer automatically replaces this version with the new one "
            "while preserving your saved projects and settings."
        )
    if has_pro_license and current_version and target_version:
        if is_same_major_version(target_version, current_version):
            return (
                f"{base} Your activated EstiSketch Pro license will automatically "
                "carry over to this update."
            )
        return (
            f"{base} Note: This is a new major version; your current Pro license "
            "applies to your current major version and will not automatically transfer."
        )
    return base
