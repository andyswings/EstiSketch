"""Canonical PBR material slot builders for headless Blender `.glb` asset generation."""

from __future__ import annotations

import bpy


def _srgb_to_linear(c: float) -> float:
    c = max(0.0, min(1.0, float(c)))
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def _hex_to_srgb(hex_color: str) -> tuple[float, float, float]:
    h = hex_color.lstrip("#")
    return (
        int(h[0:2], 16) / 255.0,
        int(h[2:4], 16) / 255.0,
        int(h[4:6], 16) / 255.0,
    )


# (hex_srgb, roughness, metallic, alpha, estisketch_style)
CANONICAL_SLOTS: dict[str, tuple[str, float, float, float, str]] = {
    "Body": ("#E8E5DF", 0.55, 0.00, 1.0, "solid"),
    "PrimaryWood": ("#B88B5A", 0.48, 0.00, 1.0, "wood_fine"),
    "AccentWood": ("#7A5434", 0.52, 0.00, 1.0, "wood_fine"),
    "Countertop": ("#EFEFEA", 0.24, 0.00, 1.0, "granite"),
    "Marble": ("#F2F0EB", 0.20, 0.00, 1.0, "marble"),
    "Porcelain": ("#FAF9F6", 0.16, 0.00, 1.0, "porcelain"),
    "StainlessSteel": ("#C7CCD1", 0.28, 0.88, 1.0, "brushed_metal"),
    "Chrome": ("#E1E4E8", 0.12, 0.96, 1.0, "brushed_metal"),
    "BrassHardware": ("#C69E58", 0.28, 0.88, 1.0, "brushed_metal"),
    "MatteBlack": ("#232528", 0.45, 0.25, 1.0, "brushed_metal"),
    "DarkGlass": ("#1A1D22", 0.12, 0.20, 1.0, "solid"),
    "Glass": ("#CBE4F0", 0.08, 0.05, 0.36, "glass"),
    "Upholstery": ("#7D848B", 0.88, 0.00, 1.0, "fabric_woven"),
    "Cushion": ("#9CA3AA", 0.90, 0.00, 1.0, "fabric_woven"),
    "Leather": ("#8E4F2C", 0.42, 0.00, 1.0, "leather"),
    "Bedding": ("#ECE8DE", 0.90, 0.00, 1.0, "fabric_woven"),
    "Pillow": ("#CFD4D9", 0.88, 0.00, 1.0, "fabric_woven"),
    "Screen": ("#16181D", 0.14, 0.15, 1.0, "solid"),
    "LightDiffuser": ("#FFF7E0", 0.22, 0.00, 1.0, "solid"),
    "Foliage": ("#467343", 0.72, 0.00, 1.0, "foliage"),
    "Terracotta": ("#B86B4B", 0.75, 0.00, 1.0, "stone"),
    "Soil": ("#403126", 0.92, 0.00, 1.0, "concrete"),
    "CarPaint": ("#4D6B88", 0.22, 0.35, 1.0, "solid"),
    "TireRubber": ("#222427", 0.82, 0.00, 1.0, "solid"),
    "Headlight": ("#FFFBE8", 0.10, 0.00, 1.0, "solid"),
}


def get_material(slot_name: str, *, hex_override: str | None = None) -> bpy.types.Material:
    """Return or create a canonical Blender PBR material matching EstiSketch's slot table."""
    existing = bpy.data.materials.get(slot_name)
    if existing is not None and hex_override is None:
        return existing

    hex_col, rough, metal, alpha, style = CANONICAL_SLOTS.get(
        slot_name, ("#D8D5CF", 0.55, 0.0, 1.0, "solid")
    )
    if hex_override:
        hex_col = hex_override

    mat = existing if existing is not None else bpy.data.materials.new(name=slot_name)
    mat.use_nodes = True
    mat["estisketch_style"] = style
    nt = mat.node_tree
    bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None:
        nt.nodes.clear()
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    sr, sg, sb = _hex_to_srgb(hex_col)
    bsdf.inputs["Base Color"].default_value = (
        _srgb_to_linear(sr),
        _srgb_to_linear(sg),
        _srgb_to_linear(sb),
        alpha,
    )
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metal
    if "Alpha" in bsdf.inputs:
        bsdf.inputs["Alpha"].default_value = alpha
    return mat
