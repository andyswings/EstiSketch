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
    "demo_houses/house1_gable_2bed_1_5bath_1200sqft": (
        "2-Bed 1.5-Bath Gable Home (1,200 sq ft)",
        "Demo Houses",
        "Single-story gable home with open kitchen/living area, 1.5 baths, and full fixtures.",
    ),
    "demo_houses/house2_two_story_3bed_2bath_garage_1800sqft": (
        "2-Story 3-Bed 2-Bath with Garage (1,800 sq ft)",
        "Demo Houses",
        "Two-story residence with U-shaped staircase, floor opening cutout, and attached garage.",
    ),
    "demo_houses/house3_l_shape_2bed_2bath_office_1500sqft": (
        "L-Shaped 2-Bed 2-Bath + Office (1,500 sq ft)",
        "Demo Houses",
        "L-shaped single-story plan with dedicated office, L-shaped kitchen, and asymmetric roof.",
    ),
    "bathroom_remodel/00_existing_bathroom": (
        "00 — Existing Bathroom Layout",
        "Bathroom Remodel Options",
        "Baseline existing bathroom footprint before remodel layout options.",
    ),
    "bathroom_remodel/01_option1_dry_window_open": (
        "01 — Option 1: Dry Window Open Plan",
        "Bathroom Remodel Options",
        "Open bathroom remodel layout keeping the window zone dry.",
    ),
    "bathroom_remodel/02_option2_partitioned_spa_shower": (
        "02 — Option 2: Partitioned Spa Shower",
        "Bathroom Remodel Options",
        "Bathroom layout featuring a partitioned walk-in spa shower.",
    ),
    "bathroom_remodel/03_option3_bcd_shower_linen_wall": (
        "03 — Option 3: Shower & Linen Wall",
        "Bathroom Remodel Options",
        "Remodel variant pairing a walk-in shower with a built-in linen wall.",
    ),
    "bathroom_remodel/04_option4_cd_vanity_bcd_shower": (
        "04 — Option 4: Vanity & Alcove Shower",
        "Bathroom Remodel Options",
        "Compact alcove shower paired with an extended vanity run.",
    ),
    "bathroom_remodel/05_option5_de_vanity_bcd_shower": (
        "05 — Option 5: Offset Vanity & Shower",
        "Bathroom Remodel Options",
        "Remodel study exploring an offset vanity and shower arrangement.",
    ),
    "bathroom_remodel/06_option6_bc_vanity_cde_shower": (
        "06 — Option 6: Wide Vanity & Corner Shower",
        "Bathroom Remodel Options",
        "Wide vanity layout with corner shower enclosure.",
    ),
}


def _prettify_name(raw_name: str) -> str:
    """Convert a snake/kebab-case directory or file stem into a readable title."""
    cleaned = raw_name.replace("-", " ").replace("_", " ").strip()
    return " ".join(part.capitalize() for part in cleaned.split()) or raw_name


def find_examples_root(explicit_root: str | Path | None = None) -> Path | None:
    """Locate the directory containing bundled sample projects, or ``None``."""
    candidates: list[Path] = []
    if explicit_root is not None:
        candidates.append(Path(explicit_root))
    module_path = Path(__file__).resolve()
    candidates.append(module_path.parents[2] / "examples")
    candidates.append(module_path.parent / "examples")
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "examples")
    candidates.append(Path(sys.prefix) / "share" / "estisketch" / "examples")
    snap_root = os.environ.get("SNAP")
    if snap_root:
        candidates.append(Path(snap_root) / "share" / "estisketch" / "examples")
    candidates.append(Path("/app/share/estisketch/examples"))
    candidates.append(Path("/usr/share/estisketch/examples"))

    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    return None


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
