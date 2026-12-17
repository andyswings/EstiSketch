"""Headless discovery and metadata for bundled EstiSketch sample projects.

Searches source checkouts, PyInstaller bundles, and Linux system install
locations for `.esk` / `.xml` example projects without importing GTK or Cairo.
"""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import sys
from typing import Sequence

_SUPPORTED_EXTENSIONS = (".esk", ".xml")
_CATEGORY_ORDER = {
    "Demo Houses": 0,
    "Bathroom Remodel Options": 1,
}


@dataclass(frozen=True)
class SampleProject:
    """Metadata and disk location for a built-in sample project."""

    sample_id: str
    title: str
    category: str
    description: str
    path: Path


_CURATED_SAMPLES: dict[str, tuple[str, str, str]] = {
    "demo_houses/2 Bed 1.5 Bath 1200 sq ft": (
        "2-Bed 1.5-Bath Gable Home (1,200 sq ft)",
        "Demo Houses",
        "Single-story gable home with open kitchen/living area, 1.5 baths, and full fixtures.",
    ),
    "demo_houses/2 Story 3 Bed 2 Bath with Garage": (
        "2-Story 3-Bed 2-Bath with Garage (1,800 sq ft)",
        "Demo Houses",
        "Two-story residence with staircase, floor opening cutout, and attached 2-car garage.",
    ),
    "demo_houses/simple_two_story_colonial": (
        "Two-Story Classic Colonial",
        "Demo Houses",
        "Traditional two-story colonial floor plan with multi-room layout and stairway.",
    ),
    "demo_houses/curved_sunroom_bay_window": (
        "Curved Sunroom & Bay Window Plan",
        "Demo Houses",
        "Showcases 3-point curved arc walls, bay window openings, and curved roof integration.",
    ),
    "demo_houses/cathedral_sloped_chalet": (
        "Cathedral Ceiling & Sloped-Wall Chalet",
        "Demo Houses",
        "Sloped rake walls, vaulted/cathedral room ceilings, and steep Alpine gable roof geometry.",
    ),
    "demo_houses/modern_flat_roof_loft": (
        "Modern Low-Slope Studio Loft",
        "Demo Houses",
        "Contemporary minimalist floor plan with sculptural roof plane and open-concept interior.",
    ),
    "demo_houses/two_story_open_foyer": (
        "Two-Story Open-to-Below Foyer Home",
        "Demo Houses",
        "Dramatic double-height foyer floor cutout paired with upper-floor railing overlook.",
    ),
    "demo_houses/three_story_spiral_tower": (
        "3-Story Spiral Stair Tower Residence",
        "Demo Houses",
        "Multi-level home featuring a stacked three-story spiral staircase and compact tower plan.",
    ),
    "bathroom_remodel/Existing Bathroom": (
        "Existing Bathroom Layout",
        "Bathroom Remodel Options",
        "Baseline existing bathroom footprint before remodel layout options.",
    ),
    "bathroom_remodel/Remodel Bathroom": (
        "Remodel Bathroom Concept",
        "Bathroom Remodel Options",
        "Remodeled bathroom concept comparing upgraded vanity, shower, and fixture clearances.",
    ),
}


def _prettify_name(raw_name: str) -> str:
    """Convert a snake/kebab-case directory or file stem into a readable title."""
    cleaned = raw_name.replace("-", " ").replace("_", " ").strip()
    return " ".join(part.capitalize() for part in cleaned.split()) or raw_name


def _dir_has_samples(path: Path) -> bool:
    """Return ``True`` when ``path`` exists and holds at least one `.esk`/`.xml` file."""
    if not path.is_dir():
        return False
    try:
        for entry in path.rglob("*"):
            if not entry.is_file():
                continue
            if entry.suffix.lower() not in _SUPPORTED_EXTENSIONS:
                continue
            if any(part.startswith(".") or part == "__pycache__" for part in entry.parts):
                continue
            return True
    except OSError:
        return False
    return False


def find_examples_root(explicit_root: str | Path | None = None) -> Path | None:
    """Locate the directory containing bundled sample projects, or ``None``.

    Checks PyInstaller / AppImage bundle locations before OS system directories so
    AppImage runs never pick up an empty or mismatched host install path first.
    """
    if explicit_root is not None:
        exp = Path(explicit_root)
        return exp if exp.is_dir() else None

    candidates: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "examples")

    appdir = os.environ.get("APPDIR", "").strip()
    if appdir:
        appdir_path = Path(appdir)
        candidates.append(appdir_path / "usr" / "bin" / "estisketch" / "_internal" / "examples")
        candidates.append(appdir_path / "usr" / "share" / "estisketch" / "examples")

    if getattr(sys, "frozen", False) or meipass:
        exe_dir = Path(sys.executable).resolve().parent
        candidates.append(exe_dir / "_internal" / "examples")
        candidates.append(exe_dir / "examples")

    module_path = Path(__file__).resolve()
    if len(module_path.parents) > 2:
        candidates.append(module_path.parents[2] / "examples")
    candidates.append(module_path.parent / "examples")
    candidates.append(Path(sys.prefix) / "share" / "estisketch" / "examples")

    snap_root = os.environ.get("SNAP", "").strip()
    if snap_root:
        candidates.append(Path(snap_root) / "share" / "estisketch" / "examples")
    candidates.append(Path("/app/share/estisketch/examples"))
    candidates.append(Path("/usr/share/estisketch/examples"))

    seen: set[str] = set()
    first_dir: Path | None = None
    for candidate in candidates:
        norm = os.path.normcase(os.path.abspath(str(candidate)))
        if norm in seen:
            continue
        seen.add(norm)
        if _dir_has_samples(candidate):
            return candidate
        if first_dir is None and candidate.is_dir():
            first_dir = candidate
    return first_dir


def discover_sample_projects(
    examples_root: str | Path | None = None,
) -> list[SampleProject]:
    """Scan ``examples_root`` (or standard install paths) for `.esk`/`.xml` samples."""
    root = find_examples_root(examples_root)
    if root is None:
        return []

    by_id: dict[str, SampleProject] = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if path.suffix.lower() not in _SUPPORTED_EXTENSIONS:
            continue
        if any(part.startswith(".") or part == "__pycache__" for part in path.parts):
            continue

        rel = path.relative_to(root)
        sample_id = rel.with_suffix("").as_posix()
        existing = by_id.get(sample_id)
        if existing is not None and existing.path.suffix.lower() == ".esk":
            continue

        curated = _CURATED_SAMPLES.get(sample_id)
        if curated is not None:
            title, category, description = curated
        else:
            parent_name = rel.parent.name if rel.parent != Path(".") else "General"
            category = _prettify_name(parent_name)
            title = _prettify_name(path.stem)
            description = f"Bundled sample project ({rel.as_posix()})."

        by_id[sample_id] = SampleProject(
            sample_id=sample_id,
            title=title,
            category=category,
            description=description,
            path=path,
        )

    samples = list(by_id.values())
    samples.sort(
        key=lambda s: (_CATEGORY_ORDER.get(s.category, 100), s.category, s.sample_id)
    )
    return samples


def group_samples_by_category(
    samples: Sequence[SampleProject],
) -> dict[str, list[SampleProject]]:
    """Group ``samples`` into an ordered mapping of category -> sample list."""
    grouped: dict[str, list[SampleProject]] = {}
    ordered = sorted(
        samples,
        key=lambda s: (_CATEGORY_ORDER.get(s.category, 100), s.category, s.sample_id),
    )
    for sample in ordered:
        grouped.setdefault(sample.category, []).append(sample)
    return grouped


def find_sample_by_id(
    sample_id: str,
    examples_root: str | Path | None = None,
) -> SampleProject | None:
    """Return the ``SampleProject`` matching ``sample_id``, or ``None``."""
    normalized = sample_id.strip()
    if not normalized:
        return None
    for sample in discover_sample_projects(examples_root):
        if sample.sample_id == normalized:
            return sample
    return None
