"""Generate 20 progressive QA house plans (.esk + manual drawing guides) in ``qa_test_plans/``.

Usage:
    python3 qa_test_plans/generate_qa_plans.py
"""

from __future__ import annotations

from pathlib import Path
import sys
from typing import List, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from qa_test_plans.builder_helpers import PlanMetadata, QAPlanCanvas, write_plan_artifacts  # noqa: E402
from qa_test_plans.plans_complex import COMPLEX_PLAN_BUILDERS  # noqa: E402
from qa_test_plans.plans_simple import SIMPLE_PLAN_BUILDERS  # noqa: E402


def _write_index_readme(
    out_dir: Path,
    summaries: List[Tuple[PlanMetadata, QAPlanCanvas, Path, Path]],
) -> Path:
    """Write ``qa_test_plans/README.md`` indexing all 20 QA test plans."""
    lines: List[str] = [
        "# EstiSketch Manual QA Test Plans (20 Progressive Residences)",
        "",
        (
            "This directory contains 20 progressive house plans ranging from simple single-room "
            "cabins to multi-story curved/sloped custom estates. Each plan includes:"
        ),
        "- A validated `.esk` project archive (`NN_<slug>.esk`) for reference comparison.",
        "- A detailed step-by-step manual drawing guide (`NN_<slug>_manual_guide.md`) for "
        "testing interactive drafting tools, snapping, editing, 3D view, takeoff, and exports.",
        "",
        "| # | Tier | Plan | Stories | Area (sq ft) | Roof | Files |",
        "| ---: | :--- | :--- | ---: | ---: | :--- | :--- |",
    ]
    for meta, _canvas, esk_path, guide_path in summaries:
        lines.append(
            f"| {meta.number:02d} | {meta.tier} | {meta.title} | {meta.stories} | "
            f"{meta.target_sqft:,} | {meta.roof_summary} | "
            f"[{esk_path.name}]({esk_path.name}) / [{guide_path.name}]({guide_path.name}) |"
        )
    lines.extend([
        "",
        "## Regenerating Plans",
        "```bash",
        "python3 qa_test_plans/generate_qa_plans.py",
        "```",
        "",
    ])
    readme_path = out_dir / "README.md"
    readme_path.write_text("\n".join(lines), encoding="utf-8")
    return readme_path


def generate_all(out_dir: Path | None = None) -> List[Tuple[PlanMetadata, QAPlanCanvas, Path, Path]]:
    """Build, validate, and write all 20 QA house plans and manual guides."""
    target_dir = out_dir or Path(__file__).resolve().parent
    target_dir.mkdir(parents=True, exist_ok=True)
    builders = list(SIMPLE_PLAN_BUILDERS) + list(COMPLEX_PLAN_BUILDERS)
    summaries: List[Tuple[PlanMetadata, QAPlanCanvas, Path, Path]] = []

    for builder in builders:
        meta, canvas = builder()
        esk_path, guide_path = write_plan_artifacts(target_dir, meta, canvas)
        summaries.append((meta, canvas, esk_path, guide_path))
        print(
            f"[OK] {meta.number:02d} {meta.slug} ({meta.tier}): "
            f"{len(canvas.rooms)} rooms, {len(canvas.doors)} doors, "
            f"{len(canvas.windows)} windows, {len(canvas.fixtures)} fixtures, "
            f"{len(canvas.roofs)} roofs -> {esk_path.name}"
        )

    _write_index_readme(target_dir, summaries)
    return summaries


if __name__ == "__main__":
    results = generate_all()
    print(f"\nGenerated and validated {len(results)} QA test plans successfully.")
