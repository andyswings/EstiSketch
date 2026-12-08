"""Headless data, branding, release-notes, and template helpers for the Welcome Panel.

Strictly free of GTK/Cairo imports so all release-note parsing, branding
resolution, recent-file filtering, and template aggregation can be tested
without a display server.
"""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import re
import sys
from typing import Callable, Literal, Sequence

from .plugins.api import BrandingSpec, WelcomeTemplateSpec
from .sample_projects import discover_sample_projects
from .version import APP_DESCRIPTION, __version__

_FALLBACK_HIGHLIGHTS: tuple[str, ...] = (
    "2D/3D architectural drafting with real-time OpenGL viewport and SSAO.",
    "Portable .esk project bundles, auto-save recovery, and rolling backups.",
    "Single-pitch shed roofs, parametric fixtures, stairs, and scaled PDF export.",
)

_BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
_CODE_RE = re.compile(r"`([^`]+)`")
_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")


@dataclass(frozen=True)
class ResolvedBranding:
    """Resolved startup/welcome branding metadata after plugin override checks."""

    app_title: str
    splash_image_path: Path
    welcome_banner_path: Path
    app_icon_path: Path | None
    app_icon_name: str


@dataclass(frozen=True)
class ReleaseInfo:
    """Parsed release metadata and highlights shown in the Welcome Panel."""

    version: str
    release_date: str
    description: str
    highlights: tuple[str, ...]
    notes_path: Path | None
    raw_notes: str


@dataclass(frozen=True)
class RecentProjectItem:
    """Validated recent project entry ready for Welcome Panel display."""

    path: str
    name: str
    parent_display: str


@dataclass(frozen=True)
class WelcomeTemplateItem:
    """Unified template entry sourced from a plugin or bundled sample project."""

    template_id: str
    title: str
    category: str
    description: str
    source: Literal["sample", "plugin"]
    sample_id: str = ""
    badge: str = ""
    callback: Callable[[], None] | None = None


@dataclass(frozen=True)
class WelcomePanelGeometry:
    """Responsive window and section dimensions for ``WelcomePanel``."""

    width: int
    height: int
    hero_height: int
    template_max_height: int
    left_column_width: int
    stacked: bool


def compute_welcome_panel_geometry(
    available_width: int | None = None,
    available_height: int | None = None,
) -> WelcomePanelGeometry:
    """Compute clamped Welcome Panel dimensions and layout mode for a screen size."""
    avail_w = (
        int(available_width)
        if available_width is not None and available_width > 0
        else 1280
    )
    avail_h = (
        int(available_height)
        if available_height is not None and available_height > 0
        else 800
    )

    width = max(320, min(860, int(avail_w * 0.90), max(320, avail_w - 24)))
    height = max(320, min(820, int(avail_h * 0.90), max(320, avail_h - 56)))

    if height >= 760:
        hero_height = 290
    elif height >= 660:
        hero_height = 235
    elif height >= 560:
        hero_height = 185
    else:
        hero_height = 140

    if height >= 700:
        template_max_height = 220
    elif height >= 600:
        template_max_height = 190
    else:
        template_max_height = 155

    stacked = width < 640
    left_column_width = -1 if stacked else min(340, max(240, width // 2 - 42))

    return WelcomePanelGeometry(
        width=width,
        height=height,
        hero_height=hero_height,
        template_max_height=template_max_height,
        left_column_width=left_column_width,
        stacked=stacked,
    )


def resolve_splash_image_path(override_path: Path | str | None = None) -> Path:
    """Return the filesystem path to the active startup splash/welcome banner image."""
    if override_path:
        candidate = Path(override_path)
        if candidate.is_file():
            return candidate
    return Path(__file__).resolve().parent / "Resources" / "splash.jpeg"


def resolve_welcome_banner_path(
    welcome_override: Path | str | None = None,
    splash_override: Path | str | None = None,
) -> Path:
    """Return the banner image path for the Welcome Panel with splash fallback."""
    if welcome_override:
        candidate = Path(welcome_override)
        if candidate.is_file():
            return candidate
    if splash_override:
        splash_cand = Path(splash_override)
        if splash_cand.is_file():
            return splash_cand
    free_banner = Path(__file__).resolve().parent / "Resources" / "welcome_banner.jpeg"
    if free_banner.is_file():
        return free_banner
    return resolve_splash_image_path()


def resolve_branding(
    branding: BrandingSpec | None,
    default_title: str = "EstiSketch",
) -> ResolvedBranding:
    """Resolve effective app title, splash image, and icon from an optional ``BrandingSpec``."""
    base_title = (default_title or "EstiSketch").strip() or "EstiSketch"
    if branding is not None and branding.app_title and branding.app_title.strip():
        app_title = branding.app_title.strip()
    else:
        app_title = base_title

    splash_path = resolve_splash_image_path(
        branding.splash_image_path if branding is not None else None
    )
    welcome_path = resolve_welcome_banner_path(
        branding.welcome_banner_path if branding is not None else None,
        branding.splash_image_path if branding is not None else None,
    )

    icon_path: Path | None = None
    if branding is not None and branding.app_icon_path:
        cand = Path(branding.app_icon_path)
        if cand.is_file():
            icon_path = cand

    if branding is not None and branding.app_icon_name and branding.app_icon_name.strip():
        icon_name = branding.app_icon_name.strip()
    elif icon_path is not None:
        icon_name = icon_path.stem or "estisketch"
    else:
        icon_name = "estisketch"

    if icon_path is None and icon_name == "estisketch":
        free_icon = Path(__file__).resolve().parent / "Icons" / "estisketch.png"
        if free_icon.is_file():
            icon_path = free_icon

    return ResolvedBranding(
        app_title=app_title,
        splash_image_path=splash_path,
        welcome_banner_path=welcome_path,
        app_icon_path=icon_path,
        app_icon_name=icon_name,
    )


def find_release_notes_path(explicit_path: Path | str | None = None) -> Path | None:
    """Locate ``RELEASE_NOTES.md`` across source, frozen, and installed locations."""
    if explicit_path is not None:
        candidate = Path(explicit_path)
        return candidate if candidate.is_file() else None

    module_path = Path(__file__).resolve()
    candidates: list[Path] = [
        module_path.parents[2] / "RELEASE_NOTES.md",
        module_path.parent / "RELEASE_NOTES.md",
    ]

    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "RELEASE_NOTES.md")

    candidates.append(Path(sys.prefix) / "share" / "estisketch" / "RELEASE_NOTES.md")
    snap_root = os.environ.get("SNAP")
    if snap_root:
        candidates.append(Path(snap_root) / "share" / "estisketch" / "RELEASE_NOTES.md")
    candidates.append(Path("/app/share/estisketch/RELEASE_NOTES.md"))
    candidates.append(Path("/usr/share/estisketch/RELEASE_NOTES.md"))

    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def _clean_markdown_inline(text: str, *, max_len: int = 120) -> str:
    """Strip inline markdown formatting and truncate cleanly on a word boundary."""
    cleaned = _LINK_RE.sub(r"\1", text.strip())
    cleaned = _BOLD_RE.sub(r"\1", cleaned)
    cleaned = _CODE_RE.sub(r"\1", cleaned)
    cleaned = cleaned.replace("\\", "").strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    if len(cleaned) <= max_len:
        return cleaned
    cutoff = cleaned[: max_len - 1].rsplit(" ", 1)[0].rstrip(",;:-")
    if not cutoff:
        cutoff = cleaned[: max_len - 1]
    return f"{cutoff}…"


def _extract_version_section(raw_text: str, version: str) -> str:
    """Return the markdown section matching ``version`` or the first ``## Version`` block."""
    lines = raw_text.splitlines()
    section_starts: list[tuple[int, str]] = []
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("## Version "):
            ver_label = stripped[len("## Version "):].strip()
            section_starts.append((idx, ver_label))

    if not section_starts:
        return raw_text

    target_idx = section_starts[0][0]
    norm_target = version.strip().lower()
    for pos, (start_idx, ver_label) in enumerate(section_starts):
        if ver_label.lower() == norm_target or norm_target in ver_label.lower():
            target_idx = start_idx
            next_idx = (
                section_starts[pos + 1][0]
                if pos + 1 < len(section_starts)
                else len(lines)
            )
            return "\n".join(lines[target_idx:next_idx]).strip()

    next_idx = section_starts[1][0] if len(section_starts) > 1 else len(lines)
    return "\n".join(lines[target_idx:next_idx]).strip()


def load_release_info(
    version: str = __version__,
    release_notes_path: Path | str | None = None,
) -> ReleaseInfo:
    """Parse ``RELEASE_NOTES.md`` for ``version`` highlights and release metadata."""
    notes_path = find_release_notes_path(release_notes_path)
    if notes_path is None:
        fallback_raw = (
            f"EstiSketch v{version}\n\n"
            f"{APP_DESCRIPTION}\n\n"
            "Highlights:\n" + "\n".join(f"- {item}" for item in _FALLBACK_HIGHLIGHTS)
        )
        return ReleaseInfo(
            version=version,
            release_date="",
            description=APP_DESCRIPTION,
            highlights=_FALLBACK_HIGHLIGHTS,
            notes_path=None,
            raw_notes=fallback_raw,
        )

    try:
        raw_text = notes_path.read_text(encoding="utf-8")
    except OSError:
        return ReleaseInfo(
            version=version,
            release_date="",
            description=APP_DESCRIPTION,
            highlights=_FALLBACK_HIGHLIGHTS,
            notes_path=None,
            raw_notes="",
        )

    section_text = _extract_version_section(raw_text, version)
    release_date = ""
    highlights: list[str] = []
    in_highlights = False

    for line in section_text.splitlines():
        stripped = line.strip()
        if not release_date and stripped.lower().startswith("**date:**"):
            release_date = _clean_markdown_inline(stripped[len("**date:**"):], max_len=40)
            continue
        if stripped.startswith("### "):
            heading = stripped[4:].strip().lower()
            in_highlights = heading == "highlights"
            continue
        if in_highlights and stripped.startswith("- "):
            bullet = _clean_markdown_inline(stripped[2:], max_len=120)
            if bullet:
                highlights.append(bullet)
            if len(highlights) >= 4:
                break

    if not highlights:
        highlights = list(_FALLBACK_HIGHLIGHTS)

    return ReleaseInfo(
        version=version,
        release_date=release_date,
        description=APP_DESCRIPTION,
        highlights=tuple(highlights),
        notes_path=notes_path,
        raw_notes=raw_text.strip(),
    )


def filter_existing_recent_files(
    paths: Sequence[str],
    max_items: int = 4,
) -> list[RecentProjectItem]:
    """Return deduplicated, existing recent project items up to ``max_items``."""
    if max_items <= 0:
        return []

    home_str = str(Path.home())
    seen: set[str] = set()
    items: list[RecentProjectItem] = []

    for raw in paths:
        if not raw:
            continue
        path_str = str(raw).strip()
        if not path_str or path_str in seen:
            continue
        candidate = Path(path_str)
        if not candidate.is_file():
            continue
        seen.add(path_str)
        parent_str = str(candidate.parent)
        if home_str and parent_str.startswith(home_str):
            parent_display = "~" + parent_str[len(home_str):]
        else:
            parent_display = parent_str
        items.append(
            RecentProjectItem(
                path=path_str,
                name=candidate.name,
                parent_display=parent_display or "~",
            )
        )
        if len(items) >= max_items:
            break

    return items


def collect_welcome_templates(
    plugin_templates: Sequence[WelcomeTemplateSpec] = (),
    examples_root: Path | str | None = None,
) -> list[WelcomeTemplateItem]:
    """Collect sorted plugin starter templates alongside bundled sample projects."""
    items: list[WelcomeTemplateItem] = []

    for spec in sorted(plugin_templates, key=lambda s: (s.order, s.title.lower())):
        items.append(
            WelcomeTemplateItem(
                template_id=spec.template_id,
                title=spec.title,
                category=spec.category,
                description=spec.description,
                source="plugin",
                badge=spec.badge or "Plugin",
                callback=spec.callback,
            )
        )

    for sample in discover_sample_projects(examples_root):
        items.append(
            WelcomeTemplateItem(
                template_id=f"sample:{sample.sample_id}",
                title=sample.title,
                category=sample.category,
                description=sample.description,
                source="sample",
                sample_id=sample.sample_id,
                badge=sample.category,
            )
        )

    return items
