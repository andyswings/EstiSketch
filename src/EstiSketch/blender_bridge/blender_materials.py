"""Rebuild EstiSketch procedural surface shaders on glTF-imported Blender materials.

EstiSketch's native ``.glb`` exporter writes a flat Principled BSDF per material plus
``extras`` describing the procedural pattern the GL viewport draws (``estisketch_style``,
``estisketch_pattern_scale``, ``estisketch_pattern_rotation_deg``). Blender's glTF importer
copies those extras onto each material as custom properties; :func:`upgrade_materials`
reads them and replaces the flat colour with node-based brick, siding, shingle, plank,
tile, stone, concrete, carpet, and glass shading.

UV coordinates (``TEXCOORD_0``) are in **meters**, so all pattern dimensions below are
meters. Lap siding courses use object-space Z (meters) because imported EstiSketch meshes
are baked to world space.

This module only needs ``bpy`` (imported lazily) plus the standard library so it can be
loaded by path from Blender bridge scripts or copied next to a generated bundle. The
pattern table and colour helpers are pure Python and unit-testable without Blender.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
import shutil

STYLE_PROP = "estisketch_style"
SCALE_PROP = "estisketch_pattern_scale"
ROTATION_PROP = "estisketch_pattern_rotation_deg"
UPGRADED_PROP = "estisketch_procedural"

RGB = tuple[float, float, float]


@dataclass(frozen=True)
class PatternSpec:
    """Dimensions of a running-bond / grid pattern built with Blender's Brick texture.

    Attributes:
        unit_width_m: Brick, plank, tile, or shingle tab width in meters.
        row_height_m: Course / row height in meters.
        offset: Fractional horizontal offset applied to alternating rows (``0.0`` = grid).
        mortar_m: Joint (mortar, grout, or seam) width in meters.
        mortar_srgb: Joint colour (sRGB); ``None`` darkens the base colour instead.
        variation: Per-unit brightness spread (``0.0`` = uniform).
        bump: Bump node strength for recessed joints.
    """

    unit_width_m: float
    row_height_m: float
    offset: float
    mortar_m: float
    mortar_srgb: RGB | None
    variation: float
    bump: float


_GROUT_SRGB: RGB = (0.76, 0.75, 0.72)
_MORTAR_SRGB: RGB = (0.78, 0.76, 0.72)

# Dimensions mirror the GL viewport fragment shader so Blender matches EstiSketch's 3D view.
BRICK_LIKE_SPECS: dict[str, PatternSpec] = {
    "brick": PatternSpec(0.22, 0.075, 0.5, 0.010, _MORTAR_SRGB, 0.24, 0.35),
    "tile": PatternSpec(0.35, 0.35, 0.0, 0.006, _GROUT_SRGB, 0.08, 0.15),
    "tile_offset_half": PatternSpec(0.6096, 0.3048, 0.5, 0.006, _GROUT_SRGB, 0.08, 0.15),
    "tile_offset_third": PatternSpec(0.6096, 0.3048, 0.333, 0.006, _GROUT_SRGB, 0.08, 0.15),
    "tile_hex": PatternSpec(0.2032, 0.176, 0.5, 0.005, _GROUT_SRGB, 0.10, 0.15),
    "tile_basketweave": PatternSpec(0.1524, 0.3048, 0.0, 0.005, _GROUT_SRGB, 0.10, 0.15),
    "wood": PatternSpec(0.90, 0.15, 0.37, 0.0025, None, 0.16, 0.10),
    "vinyl_plank": PatternSpec(1.2192, 0.1778, 0.25, 0.0020, None, 0.10, 0.08),
    "herringbone": PatternSpec(0.4064, 0.1016, 0.5, 0.0020, None, 0.14, 0.08),
    "chevron": PatternSpec(0.4064, 0.1016, 0.5, 0.0020, None, 0.14, 0.08),
    "wood_fine": PatternSpec(1.20, 0.08, 0.40, 0.0010, None, 0.08, 0.04),
    "fabric_woven": PatternSpec(0.015, 0.015, 0.50, 0.0020, None, 0.08, 0.06),
    "shingle": PatternSpec(0.305, 0.14, 0.5, 0.0040, None, 0.22, 0.30),
    "carpet_weave": PatternSpec(0.11, 0.075, 0.5, 0.0100, None, 0.06, 0.05),
}

WOOD_GRAIN_STYLES: frozenset[str] = frozenset(
    {"wood", "vinyl_plank", "herringbone", "chevron", "wood_fine"}
)
NOISE_STYLES: dict[str, tuple[float, float, float]] = {
    # style: (noise scale per meter, brightness spread, bump strength)
    "concrete": (2.5, 0.10, 0.04),
    "carpet_plush": (90.0, 0.12, 0.08),
    "grass": (35.0, 0.16, 0.08),
    "leather": (28.0, 0.08, 0.08),
    "granite": (45.0, 0.18, 0.05),
    "porcelain": (8.0, 0.015, 0.01),
    "foliage": (22.0, 0.22, 0.12),
    "solid": (12.0, 0.02, 0.0),
}
SIDING_COURSE_M = 0.16
# Herringbone/chevron are approximated by planks laid at 45 degrees.
_STYLE_EXTRA_ROTATION_DEG: dict[str, float] = {"herringbone": 45.0, "chevron": 45.0}


def srgb_to_linear(c: float) -> float:
    """Convert one display-referred sRGB channel (``0..1``) to linear light."""
    c = min(1.0, max(0.0, float(c)))
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def srgb_to_linear_rgb(rgb: RGB) -> RGB:
    """Convert an sRGB triple to linear light."""
    return (srgb_to_linear(rgb[0]), srgb_to_linear(rgb[1]), srgb_to_linear(rgb[2]))


def classify_style(style: str) -> str:
    """Return the shader-builder family for an ``estisketch_style`` value.

    Returns one of ``"brick_like"``, ``"siding"``, ``"stone"``, ``"noise"``,
    ``"glass"``, ``"marble"``, ``"brushed_metal"``, or ``"solid"`` (unknown styles
    fall back to ``"solid"``).
    """
    key = (style or "").strip().lower()
    if key in BRICK_LIKE_SPECS:
        return "brick_like"
    if key in ("siding", "stone", "glass", "marble", "brushed_metal"):
        return key
    if key in NOISE_STYLES and key != "solid":
        return "noise"
    return "solid"


def bundled_module_path() -> Path:
    """Return the absolute path of this module (for copying into Blender bundles)."""
    return Path(__file__).resolve()


def copy_into_bundle(out_dir: str | Path) -> Path:
    """Copy this module into ``out_dir`` so standalone Blender scripts can load it.

    Returns:
        Destination path of the copied ``blender_materials.py``.
    """
    dest = Path(out_dir) / "blender_materials.py"
    shutil.copyfile(bundled_module_path(), dest)
    return dest


# --------------------------------------------------------------------------------------
# Blender node graph construction (requires bpy at call time)
# --------------------------------------------------------------------------------------


class _Graph:
    """Small helper for creating and wiring shader nodes in a material node tree."""

    def __init__(self, node_tree: object) -> None:
        self.nt = node_tree
        self._x = -1400.0

    def node(self, bl_idname: str, **props: object) -> object:
        n = self.nt.nodes.new(bl_idname)  # type: ignore[attr-defined]
        n.location = (self._x, -300.0)
        self._x += 180.0
        for key, value in props.items():
            setattr(n, key, value)
        return n

    def link(self, out_socket: object, in_socket: object) -> None:
        self.nt.links.new(out_socket, in_socket)  # type: ignore[attr-defined]


def _input(node: object, *names: str) -> object | None:
    inputs = getattr(node, "inputs", None)
    if inputs is None:
        return None
    for name in names:
        sock = inputs.get(name)
        if sock is not None:
            return sock
    return None


def _set_input(node: object, value: object, *names: str) -> None:
    sock = _input(node, *names)
    if sock is not None:
        sock.default_value = value  # type: ignore[attr-defined]


def _uv_vector(g: _Graph, scale: float, rotation_deg: float) -> object:
    """Return a socket with UV coordinates (meters) scaled/rotated like the GL shader."""
    tex = g.node("ShaderNodeTexCoord")
    mapping = g.node("ShaderNodeMapping")
    inv = 1.0 / max(0.1, float(scale))
    _set_input(mapping, (inv, inv, inv), "Scale")
    _set_input(mapping, (0.0, 0.0, math.radians(rotation_deg)), "Rotation")
    g.link(tex.outputs["UV"], mapping.inputs["Vector"])
    return mapping.outputs["Vector"]


def _scale_color(g: _Graph, color_socket: object, factor_socket: object) -> object:
    """Multiply an RGB socket by a scalar socket (vector math keeps it version-agnostic)."""
    vm = g.node("ShaderNodeVectorMath", operation="SCALE")
    g.link(color_socket, vm.inputs[0])
    g.link(factor_socket, _input(vm, "Scale"))
    return vm.outputs["Vector"]


def _rgb_node(g: _Graph, rgb: RGB) -> object:
    n = g.node("ShaderNodeRGB")
    n.outputs[0].default_value = (rgb[0], rgb[1], rgb[2], 1.0)
    return n.outputs[0]


def _connect_bump(g: _Graph, bsdf: object, height_socket: object, strength: float) -> None:
    normal_in = _input(bsdf, "Normal")
    if strength <= 0.0 or normal_in is None or normal_in.is_linked:  # type: ignore[attr-defined]
        return
    bump = g.node("ShaderNodeBump")
    _set_input(bump, strength, "Strength")
    _set_input(bump, 0.004, "Distance")
    g.link(height_socket, bump.inputs["Height"])
    g.link(bump.outputs["Normal"], normal_in)


def _variation_noise(g: _Graph, vector: object, scale: float, spread: float) -> object:
    """Return a scalar socket ``1 +/- spread`` driven by noise (mottling)."""
    noise = g.node("ShaderNodeTexNoise")
    _set_input(noise, scale, "Scale")
    _set_input(noise, 4.0, "Detail")
    g.link(vector, noise.inputs["Vector"])
    mr = g.node("ShaderNodeMapRange")
    _set_input(mr, 0.3, "From Min")
    _set_input(mr, 0.7, "From Max")
    _set_input(mr, 1.0 - spread, "To Min")
    _set_input(mr, 1.0 + spread, "To Max")
    g.link(noise.outputs["Fac"], mr.inputs["Value"])
    return mr.outputs["Result"]


def _build_brick_like(g: _Graph, bsdf: object, base: RGB, style: str, vector: object) -> None:
    spec = BRICK_LIKE_SPECS[style]
    brick = g.node("ShaderNodeTexBrick", offset=spec.offset, offset_frequency=2)
    dark = tuple(c * (1.0 - spec.variation) for c in base)
    mortar = (
        srgb_to_linear_rgb(spec.mortar_srgb)
        if spec.mortar_srgb is not None
        else tuple(c * 0.45 for c in base)
    )
    _set_input(brick, (*base, 1.0), "Color1")
    _set_input(brick, (*dark, 1.0), "Color2")
    _set_input(brick, (*mortar, 1.0), "Mortar")
    _set_input(brick, 1.0, "Scale")
    _set_input(brick, spec.mortar_m, "Mortar Size")
    _set_input(brick, 0.1, "Mortar Smooth")
    _set_input(brick, 0.0, "Bias")
    _set_input(brick, spec.unit_width_m, "Brick Width")
    _set_input(brick, spec.row_height_m, "Row Height")
    g.link(vector, brick.inputs["Vector"])

    color = brick.outputs["Color"]
    if style in WOOD_GRAIN_STYLES:
        wave = g.node("ShaderNodeTexWave", wave_type="BANDS", bands_direction="X")
        _set_input(wave, 6.0, "Scale")
        _set_input(wave, 6.0, "Distortion")
        _set_input(wave, 3.0, "Detail")
        g.link(vector, wave.inputs["Vector"])
        grain = g.node("ShaderNodeMapRange")
        _set_input(grain, 0.92, "To Min")
        _set_input(grain, 1.04, "To Max")
        g.link(wave.outputs["Fac"], grain.inputs["Value"])
        color = _scale_color(g, color, grain.outputs["Result"])
    g.link(color, _input(bsdf, "Base Color"))

    # Brick "Fac" is 1.0 in the joints; invert so joints are recessed.
    inv = g.node("ShaderNodeMath", operation="SUBTRACT")
    inv.inputs[0].default_value = 1.0
    g.link(brick.outputs["Fac"], inv.inputs[1])
    _connect_bump(g, bsdf, inv.outputs["Value"], spec.bump)


def _build_siding(g: _Graph, bsdf: object, base: RGB) -> None:
    # Courses follow world-space Z so they stay level on every wall orientation.
    tex = g.node("ShaderNodeTexCoord")
    sep = g.node("ShaderNodeSeparateXYZ")
    g.link(tex.outputs["Object"], sep.inputs[0])
    div = g.node("ShaderNodeMath", operation="DIVIDE")
    div.inputs[1].default_value = SIDING_COURSE_M
    g.link(sep.outputs["Z"], div.inputs[0])
    frac = g.node("ShaderNodeMath", operation="FRACT")
    g.link(div.outputs["Value"], frac.inputs[0])
    shade = g.node("ShaderNodeMapRange")
    _set_input(shade, 0.0, "From Min")
    _set_input(shade, 0.15, "From Max")
    _set_input(shade, 0.76, "To Min")
    _set_input(shade, 1.04, "To Max")
    g.link(frac.outputs["Value"], shade.inputs["Value"])
    g.link(_scale_color(g, _rgb_node(g, base), shade.outputs["Result"]), _input(bsdf, "Base Color"))
    _connect_bump(g, bsdf, frac.outputs["Value"], 0.25)


def _build_stone(g: _Graph, bsdf: object, base: RGB, vector: object) -> None:
    vor = g.node("ShaderNodeTexVoronoi")
    _set_input(vor, 4.0, "Scale")
    g.link(vector, vor.inputs["Vector"])
    edge = g.node("ShaderNodeTexVoronoi", feature="DISTANCE_TO_EDGE")
    _set_input(edge, 4.0, "Scale")
    g.link(vector, edge.inputs["Vector"])

    var = g.node("ShaderNodeMapRange")
    _set_input(var, 0.86, "To Min")
    _set_input(var, 1.10, "To Max")
    color_fac = g.node("ShaderNodeSeparateColor") if hasattr(g.nt, "nodes") else None
    if color_fac is not None:
        g.link(vor.outputs["Color"], color_fac.inputs[0])
        g.link(color_fac.outputs[0], var.inputs["Value"])
    stone = _scale_color(g, _rgb_node(g, base), var.outputs["Result"])

    joint = g.node("ShaderNodeMapRange")
    _set_input(joint, 0.0, "From Min")
    _set_input(joint, 0.04, "From Max")
    _set_input(joint, 0.55, "To Min")
    _set_input(joint, 1.0, "To Max")
    g.link(edge.outputs["Distance"], joint.inputs["Value"])
    g.link(_scale_color(g, stone, joint.outputs["Result"]), _input(bsdf, "Base Color"))
    _connect_bump(g, bsdf, joint.outputs["Result"], 0.4)


def _build_noise(g: _Graph, bsdf: object, base: RGB, style: str, vector: object) -> None:
    scale, spread, bump = NOISE_STYLES[style]
    fac = _variation_noise(g, vector, scale, spread)
    g.link(_scale_color(g, _rgb_node(g, base), fac), _input(bsdf, "Base Color"))
    _connect_bump(g, bsdf, fac, bump)


def _build_marble(g: _Graph, bsdf: object, base: RGB, vector: object) -> None:
    wave = g.node("ShaderNodeTexWave", wave_type="BANDS")
    _set_input(wave, 2.5, "Scale")
    _set_input(wave, 8.0, "Distortion")
    _set_input(wave, 5.0, "Detail")
    g.link(vector, wave.inputs["Vector"])
    vein = g.node("ShaderNodeMapRange")
    _set_input(vein, 0.78, "To Min")
    _set_input(vein, 1.06, "To Max")
    g.link(wave.outputs["Fac"], vein.inputs["Value"])
    g.link(_scale_color(g, _rgb_node(g, base), vein.outputs["Result"]), _input(bsdf, "Base Color"))
    _connect_bump(g, bsdf, vein.outputs["Result"], 0.02)


def _build_brushed_metal(g: _Graph, bsdf: object, base: RGB, vector: object) -> None:
    wave = g.node("ShaderNodeTexWave", wave_type="BANDS", bands_direction="X")
    _set_input(wave, 120.0, "Scale")
    _set_input(wave, 1.2, "Distortion")
    _set_input(wave, 2.0, "Detail")
    g.link(vector, wave.inputs["Vector"])
    streak = g.node("ShaderNodeMapRange")
    _set_input(streak, 0.94, "To Min")
    _set_input(streak, 1.04, "To Max")
    g.link(wave.outputs["Fac"], streak.inputs["Value"])
    g.link(_scale_color(g, _rgb_node(g, base), streak.outputs["Result"]), _input(bsdf, "Base Color"))
    _connect_bump(g, bsdf, streak.outputs["Result"], 0.04)


def _build_glass(bsdf: object, mat: object) -> None:
    _set_input(bsdf, 1.0, "Transmission Weight", "Transmission")
    _set_input(bsdf, 0.03, "Roughness")
    _set_input(bsdf, 1.48, "IOR")
    alpha = _input(bsdf, "Alpha")
    if alpha is not None and not alpha.is_linked:  # type: ignore[attr-defined]
        # Physically based transmission replaces the viewport's alpha-blended glass.
        alpha.default_value = 1.0  # type: ignore[attr-defined]
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = "DITHERED"  # type: ignore[attr-defined]


def _principled(node_tree: object) -> object | None:
    for n in node_tree.nodes:  # type: ignore[attr-defined]
        if getattr(n, "type", "") == "BSDF_PRINCIPLED":
            return n
    return None


def upgrade_material(mat: object) -> bool:
    """Add procedural shading to one EstiSketch material. Returns True when modified.

    Materials without an ``estisketch_style`` custom property, without a Principled BSDF,
    with a texture-linked base colour, or already upgraded are left untouched.
    """
    style = str(mat.get(STYLE_PROP) or "").strip().lower()  # type: ignore[attr-defined]
    if not style or mat.get(UPGRADED_PROP):  # type: ignore[attr-defined]
        return False
    nt = getattr(mat, "node_tree", None)
    if nt is None:
        return False
    bsdf = _principled(nt)
    base_in = _input(bsdf, "Base Color") if bsdf is not None else None
    if bsdf is None or base_in is None or base_in.is_linked:  # type: ignore[attr-defined]
        return False

    base: RGB = tuple(base_in.default_value[:3])  # type: ignore[attr-defined,assignment]
    scale = float(mat.get(SCALE_PROP, 1.0) or 1.0)  # type: ignore[attr-defined]
    rotation = float(mat.get(ROTATION_PROP, 0.0) or 0.0)  # type: ignore[attr-defined]
    rotation += _STYLE_EXTRA_ROTATION_DEG.get(style, 0.0)
    family = classify_style(style)
    g = _Graph(nt)

    if family == "glass":
        _build_glass(bsdf, mat)
    elif family == "siding":
        _build_siding(g, bsdf, base)
    else:
        vector = _uv_vector(g, scale, rotation)
        if family == "brick_like":
            _build_brick_like(g, bsdf, base, style, vector)
        elif family == "stone":
            _build_stone(g, bsdf, base, vector)
        elif family == "marble":
            _build_marble(g, bsdf, base, vector)
        elif family == "brushed_metal":
            _build_brushed_metal(g, bsdf, base, vector)
        elif family == "noise":
            _build_noise(g, bsdf, base, style, vector)
        else:
            _build_noise(g, bsdf, base, "solid", vector)

    mat[UPGRADED_PROP] = True  # type: ignore[index]
    return True


def upgrade_materials(materials: object = None) -> int:
    """Upgrade every EstiSketch material (default: all of ``bpy.data.materials``).

    Returns:
        Number of materials that received procedural shading.
    """
    if materials is None:
        import bpy

        materials = list(bpy.data.materials)
    count = 0
    for mat in materials:  # type: ignore[attr-defined]
        if upgrade_material(mat):
            count += 1
    return count
