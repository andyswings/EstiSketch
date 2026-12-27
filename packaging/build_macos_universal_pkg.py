#!/usr/bin/env python3
"""Combine Apple Silicon (arm64) and Intel (x86_64) macOS .pkg installers into one universal .pkg.

Wraps the component packages from both Conda Constructor Distribution `.pkg` installers
inside a single Distribution `.pkg` with `hostArchitectures="arm64,x86_64"`.  Installer.app
evaluates `estisketch_is_arm64()` at install time so only the matching native architecture
payload is installed on the user's Mac (no Rosetta 2 required).
"""

from __future__ import annotations

import argparse
import copy
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import urllib.parse
import xml.etree.ElementTree as ET

_ARCH_CHECK_SCRIPT = """
function estisketch_is_arm64() {
    try {
        var opt = system.sysctl('hw.optional.arm64');
        if (opt == 1 || opt === '1' || opt === true) {
            return true;
        }
    } catch (e) {}
    try {
        var machine = system.sysctl('hw.machine');
        if (machine && String(machine).indexOf('arm64') === 0) {
            return true;
        }
    } catch (e) {}
    return false;
}
""".strip()

_CHOICE_REF_RE = re.compile(r"choices\[(['\"])([^'\"]+)\1\]")
_CHOICE_JS_ATTRS = (
    "selected",
    "start_selected",
    "enabled",
    "start_enabled",
    "visible",
    "start_visible",
)


def _and_js(guard: str, expr: str | None) -> str:
    """Combine an architecture JS guard with an existing XML boolean or JS expression."""
    if expr is None:
        return guard
    cleaned = expr.strip()
    if not cleaned or cleaned.lower() == "true":
        return guard
    if cleaned.lower() == "false":
        return "false"
    return f"({guard}) && ({cleaned})"


def _rewrite_choice_refs(expr: str, choice_id_map: dict[str, str]) -> str:
    """Rewrite `choices['orig']` references inside Installer JS expressions."""

    def _replace(match: re.Match[str]) -> str:
        quote = match.group(1)
        orig_id = match.group(2)
        mapped = choice_id_map.get(orig_id, orig_id)
        return f"choices[{quote}{mapped}{quote}]"

    return _CHOICE_REF_RE.sub(_replace, expr)


def _namespace_components(
    src_dir: Path,
    merged_dir: Path,
    arch: str,
) -> tuple[dict[str, str], dict[str, str]]:
    """Copy `*.pkg` component dirs into `merged_dir` with arch-namespaced identifiers.

    Returns `(pkg_id_map, pkg_dir_map)` mapping original `PackageInfo` identifiers and
    directory basenames to their namespaced counterparts.
    """
    comp_dirs = sorted(p for p in src_dir.iterdir() if p.is_dir() and p.name.endswith(".pkg"))
    if not comp_dirs:
        raise RuntimeError(f"No component *.pkg directories found in {src_dir}")

    pkg_id_map: dict[str, str] = {}
    pkg_dir_map: dict[str, str] = {}

    for comp in comp_dirs:
        dest_name = f"{arch}__{comp.name}"
        dest_dir = merged_dir / dest_name
        shutil.copytree(comp, dest_dir, symlinks=True)

        pkg_info_path = dest_dir / "PackageInfo"
        if not pkg_info_path.is_file():
            raise RuntimeError(f"Missing PackageInfo in component package {dest_dir}")

        tree = ET.parse(pkg_info_path)
        root = tree.getroot()
        orig_id = root.attrib.get("identifier", "").strip()
        if not orig_id:
            raise RuntimeError(f"Missing identifier attribute in {pkg_info_path}")

        new_id = f"{orig_id}.{arch}"
        root.attrib["identifier"] = new_id
        tree.write(pkg_info_path, encoding="utf-8", xml_declaration=True)

        pkg_id_map[orig_id] = new_id
        pkg_dir_map[comp.name] = dest_name

    return pkg_id_map, pkg_dir_map


def _rewrite_outline_lines(
    parent: ET.Element,
    choice_id_map: dict[str, str],
) -> list[ET.Element]:
    """Deep-copy `<line>` entries from `<choices-outline>` and rewrite choice IDs."""
    lines: list[ET.Element] = []
    for child in parent:
        if child.tag != "line":
            continue
        cloned = copy.deepcopy(child)
        for line_el in cloned.iter("line"):
            orig_choice = line_el.attrib.get("choice")
            if orig_choice is not None:
                line_el.attrib["choice"] = choice_id_map.get(orig_choice, orig_choice)
        lines.append(cloned)
    return lines


def _rewrite_choice(
    choice_el: ET.Element,
    arch: str,
    guard: str,
    choice_id_map: dict[str, str],
    pkg_id_map: dict[str, str],
) -> ET.Element:
    """Clone and architecture-guard a `<choice>` element and its `<pkg-ref>` children."""
    cloned = copy.deepcopy(choice_el)
    orig_id = cloned.attrib.get("id", "").strip()
    if orig_id:
        cloned.attrib["id"] = choice_id_map.get(orig_id, f"{orig_id}__{arch}")

    for attr in _CHOICE_JS_ATTRS:
        if attr in cloned.attrib:
            cloned.attrib[attr] = _rewrite_choice_refs(cloned.attrib[attr], choice_id_map)

    for pkg_ref in cloned.findall("pkg-ref"):
        ref_id = pkg_ref.attrib.get("id", "").strip()
        if ref_id:
            pkg_ref.attrib["id"] = pkg_id_map.get(ref_id, f"{ref_id}.{arch}")

    orig_visible = cloned.attrib.get("visible")
    orig_start_visible = cloned.attrib.pop("start_visible", None)
    if any((
        orig_visible is not None and orig_visible.strip().lower() == "false",
        orig_start_visible is not None and orig_start_visible.strip().lower() == "false",
    )):
        cloned.attrib["visible"] = "false"
    else:
        cloned.attrib["visible"] = _and_js(guard, orig_visible or orig_start_visible)

    orig_enabled = cloned.attrib.get("enabled")
    orig_start_enabled = cloned.attrib.pop("start_enabled", None)
    if any((
        orig_enabled is not None and orig_enabled.strip().lower() == "false",
        orig_start_enabled is not None and orig_start_enabled.strip().lower() == "false",
    )):
        cloned.attrib["enabled"] = "false"
    else:
        cloned.attrib["enabled"] = _and_js(guard, orig_enabled or orig_start_enabled)

    orig_selected = cloned.attrib.get("selected")
    orig_start_selected = cloned.attrib.get("start_selected")
    is_mandatory = any((
        orig_visible is not None and orig_visible.strip().lower() == "false",
        orig_enabled is not None and orig_enabled.strip().lower() == "false",
        orig_start_enabled is not None and orig_start_enabled.strip().lower() == "false",
        orig_selected is not None,
    ))
    if is_mandatory:
        sel_expr = _and_js(guard, orig_selected or orig_start_selected)
        cloned.attrib["selected"] = sel_expr
        cloned.attrib["start_selected"] = sel_expr
    else:
        cloned.attrib["start_selected"] = _and_js(guard, orig_start_selected)
        cloned.attrib.pop("selected", None)

    return cloned


def _rewrite_top_pkg_ref(
    ref_el: ET.Element,
    arch: str,
    pkg_id_map: dict[str, str],
    pkg_dir_map: dict[str, str],
) -> ET.Element:
    """Clone a top-level `<pkg-ref>` and rewrite its ID and `#component.pkg` target."""
    cloned = copy.deepcopy(ref_el)
    orig_id = cloned.attrib.get("id", "").strip()
    if orig_id:
        cloned.attrib["id"] = pkg_id_map.get(orig_id, f"{orig_id}.{arch}")

    raw_text = (cloned.text or "").strip()
    if raw_text.startswith("#"):
        decoded = urllib.parse.unquote(raw_text[1:])
        if decoded.startswith("./"):
            decoded = decoded[2:]
        mapped_dir = pkg_dir_map.get(decoded)
        if mapped_dir is None:
            raise RuntimeError(
                f"Unable to map component package reference '{raw_text}' for arch '{arch}'"
            )
        cloned.text = f"#{mapped_dir}"

    return cloned


def merge_expanded_macos_pkgs(
    arm64_dir: Path,
    x86_64_dir: Path,
    merged_dir: Path,
) -> Path:
    """Merge expanded arm64 and x86_64 Constructor `.pkg` trees into `merged_dir`.

    Copies component packages with architecture-namespaced directory names and
    `PackageInfo` identifiers, copies `Resources/` from the arm64 tree (falling
    back to x86_64), and writes a combined `Distribution` XML selecting only the
    matching native architecture at install time.

    Args:
        arm64_dir: Path to an expanded Apple Silicon `.pkg` directory.
        x86_64_dir: Path to an expanded Intel `.pkg` directory.
        merged_dir: Destination directory for the combined expanded `.pkg`.

    Returns:
        Path to the generated `merged_dir / "Distribution"` XML file.
    """
    arm64_dist = arm64_dir / "Distribution"
    x86_64_dist = x86_64_dir / "Distribution"
    if not arm64_dist.is_file():
        raise FileNotFoundError(f"Missing arm64 Distribution file: {arm64_dist}")
    if not x86_64_dist.is_file():
        raise FileNotFoundError(f"Missing x86_64 Distribution file: {x86_64_dist}")

    if merged_dir.exists():
        shutil.rmtree(merged_dir)
    merged_dir.mkdir(parents=True, exist_ok=True)

    res_src = arm64_dir / "Resources"
    if not res_src.is_dir():
        res_src = x86_64_dir / "Resources"
    if res_src.is_dir():
        shutil.copytree(res_src, merged_dir / "Resources", symlinks=True)

    arm64_tree = ET.parse(arm64_dist)
    arm64_root = arm64_tree.getroot()
    x86_64_tree = ET.parse(x86_64_dist)
    x86_64_root = x86_64_tree.getroot()

    merged_root = copy.deepcopy(arm64_root)
    for tag in ("choices-outline", "choice", "pkg-ref"):
        for elem in list(merged_root.findall(tag)):
            merged_root.remove(elem)

    existing_options = list(merged_root.findall("options"))
    if existing_options:
        options_el = existing_options[0]
        for extra_el in existing_options[1:]:
            for attr_key, attr_val in extra_el.attrib.items():
                if attr_key == "hostArchitectures":
                    continue
                if not options_el.attrib.get(attr_key):
                    options_el.attrib[attr_key] = attr_val
            merged_root.remove(extra_el)
    else:
        options_el = ET.Element("options")
        merged_root.insert(0, options_el)
    options_el.attrib["hostArchitectures"] = "arm64,x86_64"

    merged_outline = ET.Element("choices-outline")
    merged_choices: list[ET.Element] = []
    merged_pkg_refs: list[ET.Element] = []

    arch_specs = (
        ("arm64", "estisketch_is_arm64()", arm64_dir, arm64_root),
        ("x86_64", "!estisketch_is_arm64()", x86_64_dir, x86_64_root),
    )

    for arch, guard, src_dir, arch_root in arch_specs:
        pkg_id_map, pkg_dir_map = _namespace_components(src_dir, merged_dir, arch)
        choice_id_map: dict[str, str] = {}
        for choice_el in arch_root.findall("choice"):
            orig_id = choice_el.attrib.get("id", "").strip()
            if orig_id:
                choice_id_map[orig_id] = f"{orig_id}__{arch}"

        outline_el = arch_root.find("choices-outline")
        if outline_el is not None:
            for line_el in _rewrite_outline_lines(outline_el, choice_id_map):
                merged_outline.append(line_el)

        for choice_el in arch_root.findall("choice"):
            merged_choices.append(
                _rewrite_choice(choice_el, arch, guard, choice_id_map, pkg_id_map)
            )

        for ref_el in arch_root.findall("pkg-ref"):
            merged_pkg_refs.append(
                _rewrite_top_pkg_ref(ref_el, arch, pkg_id_map, pkg_dir_map)
            )

    merged_root.append(merged_outline)
    for choice_el in merged_choices:
        merged_root.append(choice_el)
    for ref_el in merged_pkg_refs:
        merged_root.append(ref_el)

    script_el = ET.Element("script")
    script_el.text = f"\n{_ARCH_CHECK_SCRIPT}\n"
    merged_root.append(script_el)

    out_dist = merged_dir / "Distribution"
    ET.ElementTree(merged_root).write(out_dist, encoding="utf-8", xml_declaration=True)
    return out_dist


def build_universal_macos_pkg(
    arm64_pkg: Path,
    x86_64_pkg: Path,
    output_pkg: Path,
) -> Path:
    """Expand two flat macOS `.pkg` files, merge them, and flatten to `output_pkg`."""
    arm64_pkg = arm64_pkg.resolve()
    x86_64_pkg = x86_64_pkg.resolve()
    output_pkg = output_pkg.resolve()

    if not arm64_pkg.is_file():
        raise FileNotFoundError(f"arm64 .pkg not found: {arm64_pkg}")
    if not x86_64_pkg.is_file():
        raise FileNotFoundError(f"x86_64 .pkg not found: {x86_64_pkg}")
    if shutil.which("pkgutil") is None:
        raise RuntimeError("pkgutil is required to build a universal macOS .pkg (run on macOS)")

    with tempfile.TemporaryDirectory(prefix="es_mac_univ_") as tmp:
        tmp_root = Path(tmp)
        arm64_dir = tmp_root / "arm64"
        x86_64_dir = tmp_root / "x86_64"
        merged_dir = tmp_root / "merged"

        subprocess.run(["pkgutil", "--expand", str(arm64_pkg), str(arm64_dir)], check=True)
        subprocess.run(["pkgutil", "--expand", str(x86_64_pkg), str(x86_64_dir)], check=True)
        merge_expanded_macos_pkgs(arm64_dir, x86_64_dir, merged_dir)

        output_pkg.parent.mkdir(parents=True, exist_ok=True)
        tmp_out = output_pkg.with_suffix(f"{output_pkg.suffix}.tmp")
        if tmp_out.exists():
            tmp_out.unlink()
        subprocess.run(["pkgutil", "--flatten", str(merged_dir), str(tmp_out)], check=True)
        os.replace(tmp_out, output_pkg)

    return output_pkg


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for combining arm64 and x86_64 macOS `.pkg` installers."""
    parser = argparse.ArgumentParser(
        description=(
            "Combine separate arm64 and x86_64 macOS Constructor .pkg installers "
            "into a single Distribution .pkg."
        )
    )
    parser.add_argument("--arm64", type=Path, required=True, help="Path to arm64 .pkg installer")
    parser.add_argument("--x86-64", type=Path, required=True, help="Path to x86_64 .pkg installer")
    parser.add_argument("--output", type=Path, required=True, help="Output universal .pkg path")
    args = parser.parse_args(argv)

    out_path = build_universal_macos_pkg(args.arm64, args.x86_64, args.output)
    size_mb = out_path.stat().st_size / (1024 * 1024)
    print(f"Created universal macOS installer: {out_path} ({size_mb:.1f} MiB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
