"""Headless PBR material preset registry and external material/texture importer.

Manages EstiSketch's built-in architectural PBR presets (wood grain, woven fabrics,
leather, marble, granite, brushed metals, vitreous porcelain, glass, foliage) alongside
user-imported image textures, PBR texture folders (Poly Haven / AmbientCG / Blender),
and Wavefront ``.mtl`` material libraries stored under ``get_config_dir()/materials/``.

Kept strictly free of GTK, Cairo, and ``bpy`` imports for headless unit testing.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path
import re
import shutil
import struct
from typing import TypedDict
import zlib

from .config import get_config_dir

RGBColor = tuple[float, float, float]


class MaterialOverrideKwargs(TypedDict, total=False):
    """Keyword arguments compatible with ``MaterialOverrideIR``."""

    color: RGBColor
    roughness: float
    metallic: float
    style: str
    pattern_scale: float
    texture_id: str


def _as_float(value: object, default: float) -> float:
    """Coerce a JSON-loaded numeric value to ``float``, falling back to ``default``."""
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return default
    return default


@dataclass(frozen=True)
class MaterialPreset:
    """Architectural PBR surface preset usable on fixtures, furniture, and 3D paint.

    Attributes:
        id: Unique snake_case material identifier.
        name: Human-readable display label.
        category: Category grouping (``Wood``, ``Fabric & Leather``, ``Stone & Countertop``,
            ``Metal``, ``Ceramic & Glass``, ``Imported``).
        style: Rust ``MaterialStyle`` token (e.g. ``wood_fine``, ``fabric_woven``,
            ``marble``, ``granite``, ``brushed_metal``, ``porcelain``).
        color_rgb: Display-referred sRGB base color ``(r, g, b)`` in ``0.0..=1.0``.
        roughness: PBR microsurface roughness in ``0.0..=1.0``.
        metallic: PBR metallic factor in ``0.0..=1.0``.
        pattern_scale: Procedural or texture UV tile scale in **meters** (`1.0` default).
        albedo_texture_path: Optional path to imported PNG/JPEG albedo map on disk.
        source: Origin description (e.g. ``Built-in PBR``, ``Imported Texture``).
        description: Short material summary.
    """

    id: str
    name: str
    category: str
    style: str
    color_rgb: RGBColor
    roughness: float = 0.50
    metallic: float = 0.0
    pattern_scale: float = 1.0
    albedo_texture_path: str = ""
    source: str = "Built-in PBR"
    description: str = ""


BUILTIN_MATERIALS: dict[str, MaterialPreset] = {
    # ── Wood ──
    "warm_oak": MaterialPreset(
        id="warm_oak",
        name="Warm White Oak",
        category="Wood",
        style="wood_fine",
        color_rgb=(0.72, 0.54, 0.35),
        roughness=0.48,
        description="Natural satin white oak grain",
    ),
    "walnut": MaterialPreset(
        id="walnut",
        name="American Walnut",
        category="Wood",
        style="wood_fine",
        color_rgb=(0.36, 0.24, 0.16),
        roughness=0.44,
        description="Rich dark walnut hardwood",
    ),
    "white_oak": MaterialPreset(
        id="white_oak",
        name="Nordic Pale Oak",
        category="Wood",
        style="wood_fine",
        color_rgb=(0.82, 0.72, 0.58),
        roughness=0.52,
        description="Bleached matte Scandinavian oak",
    ),
    "maple_natural": MaterialPreset(
        id="maple_natural",
        name="Natural Hard Maple",
        category="Wood",
        style="wood_fine",
        color_rgb=(0.84, 0.69, 0.49),
        roughness=0.45,
        description="Light honey-toned maple veneer",
    ),
    "espresso_wood": MaterialPreset(
        id="espresso_wood",
        name="Espresso Stained Ash",
        category="Wood",
        style="wood_fine",
        color_rgb=(0.22, 0.17, 0.14),
        roughness=0.46,
        description="Deep espresso dark stained wood",
    ),
    "butcher_block": MaterialPreset(
        id="butcher_block",
        name="End-Grain Butcher Block",
        category="Wood",
        style="wood_fine",
        color_rgb=(0.66, 0.47, 0.28),
        roughness=0.40,
        description="Oiled hardwood worktop",
    ),
    # ── Fabric & Leather ──
    "linen_oat": MaterialPreset(
        id="linen_oat",
        name="Oatmeal Belgian Linen",
        category="Fabric & Leather",
        style="fabric_woven",
        color_rgb=(0.84, 0.80, 0.73),
        roughness=0.90,
        description="Breathable woven natural linen",
    ),
    "boucle_cream": MaterialPreset(
        id="boucle_cream",
        name="Cream Boucle",
        category="Fabric & Leather",
        style="fabric_woven",
        color_rgb=(0.91, 0.89, 0.84),
        roughness=0.94,
        description="Textured ivory boucle upholstery",
    ),
    "charcoal_weave": MaterialPreset(
        id="charcoal_weave",
        name="Charcoal Tweed Weave",
        category="Fabric & Leather",
        style="fabric_woven",
        color_rgb=(0.30, 0.32, 0.35),
        roughness=0.88,
        description="Tailored dark charcoal upholstery",
    ),
    "navy_velvet": MaterialPreset(
        id="navy_velvet",
        name="Deep Navy Upholstery",
        category="Fabric & Leather",
        style="fabric_woven",
        color_rgb=(0.18, 0.25, 0.38),
        roughness=0.82,
        description="Soft navy performance fabric",
    ),
    "sage_fabric": MaterialPreset(
        id="sage_fabric",
        name="Sage Chenille",
        category="Fabric & Leather",
        style="fabric_woven",
        color_rgb=(0.48, 0.56, 0.49),
        roughness=0.88,
        description="Muted sage woven upholstery",
    ),
    "cognac_leather": MaterialPreset(
        id="cognac_leather",
        name="Cognac Saddle Leather",
        category="Fabric & Leather",
        style="leather",
        color_rgb=(0.56, 0.31, 0.17),
        roughness=0.42,
        description="Full-grain tanned cognac leather",
    ),
    "espresso_leather": MaterialPreset(
        id="espresso_leather",
        name="Espresso Club Leather",
        category="Fabric & Leather",
        style="leather",
        color_rgb=(0.24, 0.17, 0.14),
        roughness=0.44,
        description="Supple dark espresso leather",
    ),
    # ── Stone & Countertop ──
    "carrara_marble": MaterialPreset(
        id="carrara_marble",
        name="Carrara Veined Marble",
        category="Stone & Countertop",
        style="marble",
        color_rgb=(0.95, 0.94, 0.93),
        roughness=0.20,
        description="Honed white marble with soft grey veins",
    ),
    "calacatta_gold": MaterialPreset(
        id="calacatta_gold",
        name="Calacatta Warm Marble",
        category="Stone & Countertop",
        style="marble",
        color_rgb=(0.96, 0.94, 0.90),
        roughness=0.18,
        description="Polished bright stone with warm veining",
    ),
    "speckled_granite": MaterialPreset(
        id="speckled_granite",
        name="charcoal Granite",
        category="Stone & Countertop",
        style="granite",
        color_rgb=(0.42, 0.42, 0.43),
        roughness=0.24,
        description="Mineral-flecked natural granite",
    ),
    "warm_quartz": MaterialPreset(
        id="warm_quartz",
        name="Warm Quartz Stone",
        category="Stone & Countertop",
        style="granite",
        color_rgb=(0.92, 0.90, 0.87),
        roughness=0.22,
        description="Fine-flecked engineered quartz",
    ),
    "honed_concrete": MaterialPreset(
        id="honed_concrete",
        name="Honed Architectural Concrete",
        category="Stone & Countertop",
        style="concrete",
        color_rgb=(0.64, 0.64, 0.62),
        roughness=0.68,
        description="Troweled matte gray concrete",
    ),
    "terracotta_clay": MaterialPreset(
        id="terracotta_clay",
        name="Natural Terracotta Clay",
        category="Stone & Countertop",
        style="stone",
        color_rgb=(0.72, 0.42, 0.29),
        roughness=0.76,
        description="Unglazed ceramic planter clay",
    ),
    # ── Metal ──
    "brushed_stainless": MaterialPreset(
        id="brushed_stainless",
        name="Brushed Stainless Steel",
        category="Metal",
        style="brushed_metal",
        color_rgb=(0.76, 0.78, 0.80),
        roughness=0.28,
        metallic=0.88,
        description="Directional satin stainless steel",
    ),
    "polished_chrome": MaterialPreset(
        id="polished_chrome",
        name="Polished Chrome",
        category="Metal",
        style="brushed_metal",
        color_rgb=(0.88, 0.90, 0.93),
        roughness=0.12,
        metallic=0.96,
        description="Mirror-bright faucet & fixture chrome",
    ),
    "satin_brass": MaterialPreset(
        id="satin_brass",
        name="Satin Brushed Brass",
        category="Metal",
        style="brushed_metal",
        color_rgb=(0.78, 0.62, 0.34),
        roughness=0.28,
        metallic=0.88,
        description="Warm architectural champagne brass",
    ),
    "matte_black_metal": MaterialPreset(
        id="matte_black_metal",
        name="Matte Black Anodized Metal",
        category="Metal",
        style="brushed_metal",
        color_rgb=(0.15, 0.16, 0.18),
        roughness=0.44,
        metallic=0.45,
        description="Architectural matte black hardware",
    ),
    # ── Ceramic, Painted & Glass ──
    "vitreous_porcelain": MaterialPreset(
        id="vitreous_porcelain",
        name="Vitreous White Porcelain",
        category="Ceramic & Glass",
        style="porcelain",
        color_rgb=(0.97, 0.97, 0.96),
        roughness=0.16,
        description="High-gloss sanitary ceramic enamel",
    ),
    "painted_matte_white": MaterialPreset(
        id="painted_matte_white",
        name="Satin Painted Millwork White",
        category="Ceramic & Glass",
        style="solid",
        color_rgb=(0.93, 0.92, 0.89),
        roughness=0.45,
        description="Crisp cabinet & millwork lacquer",
    ),
    "clear_glass": MaterialPreset(
        id="clear_glass",
        name="Clear Architectural Glass",
        category="Ceramic & Glass",
        style="glass",
        color_rgb=(0.74, 0.86, 0.92),
        roughness=0.06,
        metallic=0.08,
        description="Low-iron translucent architectural glass",
    ),
    "frosted_glass": MaterialPreset(
        id="frosted_glass",
        name="Frosted Privacy Glass",
        category="Ceramic & Glass",
        style="glass",
        color_rgb=(0.86, 0.90, 0.92),
        roughness=0.35,
        metallic=0.02,
        description="Acid-etched translucent glass",
    ),
    "sage_foliage": MaterialPreset(
        id="sage_foliage",
        name="Botanical Leaf Green",
        category="Ceramic & Glass",
        style="foliage",
        color_rgb=(0.28, 0.48, 0.27),
        roughness=0.72,
        description="Natural houseplant foliage tone",
    ),
    "lawn_grass": MaterialPreset(
        id="lawn_grass",
        name="Lawn Grass",
        category="Exterior & Landscape",
        style="grass",
        color_rgb=(0.31, 0.43, 0.22),
        roughness=0.88,
        pattern_scale=2.0,
        description="Natural residential lawn grass",
    ),
}

# Fix display title capitalization for speckled_granite without changing dict key
BUILTIN_MATERIALS["speckled_granite"] = MaterialPreset(
    id="speckled_granite",
    name="Charcoal Granite",
    category="Stone & Countertop",
    style="granite",
    color_rgb=(0.42, 0.42, 0.43),
    roughness=0.24,
    description="Mineral-flecked natural granite",
)


def _slugify(raw: str) -> str:
    cleaned = re.sub(r"[^a-z0-9_]+", "_", raw.strip().lower()).strip("_")
    return cleaned or "material"


def get_user_materials_dir(config_dir: str | Path | None = None) -> Path:
    """Return per-user custom PBR materials directory under ``get_config_dir()``."""
    base = Path(config_dir) if config_dir is not None else Path(get_config_dir())
    return base / "materials"


def _preset_from_dict(data: dict[str, object], base_dir: Path | None = None) -> MaterialPreset | None:
    mid = str(data.get("id") or "").strip()
    if not mid:
        return None
    raw_col = data.get("color_rgb", [0.85, 0.85, 0.85])
    if isinstance(raw_col, (list, tuple)) and len(raw_col) >= 3:
        col: RGBColor = (
            max(0.0, min(1.0, float(raw_col[0]))),
            max(0.0, min(1.0, float(raw_col[1]))),
            max(0.0, min(1.0, float(raw_col[2]))),
        )
    else:
        col = (0.85, 0.85, 0.85)
    tex_raw = str(data.get("albedo_texture_path") or "").strip()
    if tex_raw and base_dir is not None and not Path(tex_raw).is_absolute():
        cand = base_dir / tex_raw
        if cand.is_file():
            tex_raw = str(cand)
    return MaterialPreset(
        id=mid,
        name=str(data.get("name") or mid.replace("_", " ").title()),
        category=str(data.get("category") or "Imported"),
        style=str(data.get("style") or "solid"),
        color_rgb=col,
        roughness=max(0.04, min(1.0, _as_float(data.get("roughness"), 0.55) or 0.55)),
        metallic=max(0.0, min(1.0, _as_float(data.get("metallic"), 0.0))),
        pattern_scale=max(0.05, min(25.0, _as_float(data.get("pattern_scale"), 1.0) or 1.0)),
        albedo_texture_path=tex_raw,
        source=str(data.get("source") or "User Import"),
        description=str(data.get("description") or ""),
    )


def _write_user_material_json(mat_dir: Path, preset: MaterialPreset) -> None:
    mat_dir.mkdir(parents=True, exist_ok=True)
    payload = asdict(preset)
    if preset.albedo_texture_path:
        tex_p = Path(preset.albedo_texture_path)
        try:
            payload["albedo_texture_path"] = str(tex_p.relative_to(mat_dir))
        except ValueError:
            payload["albedo_texture_path"] = str(tex_p)
    (mat_dir / "material.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")


def load_user_materials(config_dir: str | Path | None = None) -> dict[str, MaterialPreset]:
    """Load all user-imported PBR materials from ``get_config_dir()/materials/``."""
    root = get_user_materials_dir(config_dir)
    out: dict[str, MaterialPreset] = {}
    if not root.is_dir():
        return out
    for sub in sorted(root.iterdir()):
        meta_path = sub / "material.json"
        if not sub.is_dir() or not meta_path.is_file():
            continue
        try:
            raw = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(raw, dict):
            preset = _preset_from_dict(raw, base_dir=sub)
            if preset is not None:
                out[preset.id] = preset
    return out


def get_all_materials(config_dir: str | Path | None = None) -> dict[str, MaterialPreset]:
    """Return built-in PBR presets merged with user-imported materials."""
    merged = dict(BUILTIN_MATERIALS)
    merged.update(load_user_materials(config_dir))
    return merged


def _unique_user_id(desired: str, root: Path) -> str:
    stem = _slugify(desired)
    cand = stem
    idx = 2
    while (root / cand).exists() or cand in BUILTIN_MATERIALS:
        cand = f"{stem}_{idx}"
        idx += 1
    return cand


def import_texture_material(
    image_path: str | Path,
    *,
    name: str = "",
    category: str = "Imported",
    style: str = "solid",
    roughness: float = 0.55,
    metallic: float = 0.0,
    pattern_scale: float = 1.0,
    color_rgb: RGBColor = (1.0, 1.0, 1.0),
    config_dir: str | Path | None = None,
) -> MaterialPreset:
    """Import a standalone PNG/JPEG texture image as a reusable EstiSketch PBR material."""
    src = Path(image_path)
    if not src.is_file():
        raise FileNotFoundError(f"Texture file not found: {src}")
    root = get_user_materials_dir(config_dir)
    root.mkdir(parents=True, exist_ok=True)
    label = name.strip() or src.stem.replace("_", " ").replace("-", " ").title()
    mat_id = _unique_user_id(label, root)
    mat_dir = root / mat_id
    mat_dir.mkdir(parents=True, exist_ok=True)
    dest_tex = mat_dir / f"albedo{src.suffix.lower() or '.png'}"
    shutil.copy2(src, dest_tex)

    preset = MaterialPreset(
        id=mat_id,
        name=label,
        category=category.strip() or "Imported",
        style=style.strip() or "solid",
        color_rgb=(
            max(0.0, min(1.0, float(color_rgb[0]))),
            max(0.0, min(1.0, float(color_rgb[1]))),
            max(0.0, min(1.0, float(color_rgb[2]))),
        ),
        roughness=max(0.04, min(1.0, float(roughness))),
        metallic=max(0.0, min(1.0, float(metallic))),
        pattern_scale=max(0.05, min(25.0, float(pattern_scale))),
        albedo_texture_path=str(dest_tex),
        source=f"Imported Texture ({src.name})",
        description=f"User texture {src.name}",
    )
    _write_user_material_json(mat_dir, preset)
    return preset


def import_pbr_folder(
    folder_path: str | Path,
    *,
    name: str = "",
    category: str = "Imported",
    pattern_scale: float = 1.0,
    config_dir: str | Path | None = None,
) -> MaterialPreset:
    """Import an external PBR folder (Poly Haven / AmbientCG / Blender texture set).

    Scans ``folder_path`` for albedo/diffuse/color maps and optional metalness/roughness clues.
    """
    folder = Path(folder_path)
    if not folder.is_dir():
        raise FileNotFoundError(f"PBR folder not found: {folder}")
    img_exts = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
    images = [p for p in sorted(folder.iterdir()) if p.is_file() and p.suffix.lower() in img_exts]
    albedo: Path | None = None
    has_metal = False
    is_wood = False
    is_fabric = False
    is_stone = False

    lower_folder = folder.name.lower()
    if any(k in lower_folder for k in ("wood", "oak", "walnut", "plank", "timber")):
        is_wood = True
    elif any(k in lower_folder for k in ("fabric", "linen", "cloth", "velvet", "boucle")):
        is_fabric = True
    elif any(k in lower_folder for k in ("marble", "granite", "stone", "concrete")):
        is_stone = True

    for img in images:
        stem = img.stem.lower()
        if albedo is None and any(
            k in stem for k in ("albedo", "diffuse", "diff", "basecolor", "base_color", "color", "col")
        ):
            albedo = img
        if "metal" in stem:
            has_metal = True

    if albedo is None and images:
        albedo = images[0]
    if albedo is None:
        raise ValueError(f"No PNG/JPG/WebP textures found inside {folder}")

    style = "solid"
    roughness = 0.55
    metallic = 0.0
    if is_wood:
        style = "wood_fine"
        roughness = 0.48
    elif is_fabric:
        style = "fabric_woven"
        roughness = 0.88
    elif is_stone:
        style = "marble" if "marble" in lower_folder else "granite"
        roughness = 0.30
    elif has_metal or any(k in lower_folder for k in ("steel", "brass", "chrome", "metal")):
        style = "brushed_metal"
        roughness = 0.28
        metallic = 0.85

    label = name.strip() or folder.name.replace("_", " ").replace("-", " ").title()
    return import_texture_material(
        albedo,
        name=label,
        category=category,
        style=style,
        roughness=roughness,
        metallic=metallic,
        pattern_scale=pattern_scale,
        color_rgb=(1.0, 1.0, 1.0),
        config_dir=config_dir,
    )


def import_mtl_library(
    mtl_path: str | Path,
    *,
    category: str = "Imported",
    pattern_scale: float = 1.0,
    config_dir: str | Path | None = None,
) -> list[MaterialPreset]:
    """Import all material definitions (``newmtl``) and ``map_Kd`` textures from an ``.mtl`` file."""
    src = Path(mtl_path)
    if not src.is_file():
        raise FileNotFoundError(f"MTL file not found: {src}")
    lines = src.read_text(encoding="utf-8", errors="replace").splitlines()
    entries: list[dict[str, object]] = []
    cur: dict[str, object] | None = None
    for line in lines:
        trimmed = line.split("#", 1)[0].strip()
        if not trimmed:
            continue
        parts = trimmed.split()
        tag = parts[0]
        if tag == "newmtl":
            if cur is not None:
                entries.append(cur)
            mat_name = " ".join(parts[1:]).strip() or "MTL_Material"
            cur = {
                "name": mat_name,
                "color": (0.85, 0.84, 0.82),
                "roughness": 0.55,
                "metallic": 0.0,
                "map_kd": "",
            }
        elif cur is not None and tag == "Kd" and len(parts) >= 4:
            cur["color"] = (
                max(0.0, min(1.0, float(parts[1]))),
                max(0.0, min(1.0, float(parts[2]))),
                max(0.0, min(1.0, float(parts[3]))),
            )
        elif cur is not None and tag == "Pr" and len(parts) >= 2:
            cur["roughness"] = max(0.04, min(1.0, float(parts[1])))
        elif cur is not None and tag == "Ns" and len(parts) >= 2:
            ns = max(0.0, float(parts[1]))
            cur["roughness"] = max(0.06, min(0.96, math.sqrt(2.0 / (ns + 2.0))))
        elif cur is not None and tag == "Pm" and len(parts) >= 2:
            cur["metallic"] = max(0.0, min(1.0, float(parts[1])))
        elif cur is not None and tag == "map_Kd" and len(parts) >= 2:
            rel = " ".join(parts[1:]).strip().replace("\\", "/")
            if rel and ".." not in Path(rel).parts:
                cand = src.parent / rel
                if cand.is_file():
                    cur["map_kd"] = str(cand)
    if cur is not None:
        entries.append(cur)

    if not entries:
        raise ValueError(f"No materials defined inside {src.name}")

    root = get_user_materials_dir(config_dir)
    root.mkdir(parents=True, exist_ok=True)
    imported: list[MaterialPreset] = []
    for entry in entries:
        mname = str(entry["name"])
        map_kd = str(entry["map_kd"])
        if map_kd and Path(map_kd).is_file():
            preset = import_texture_material(
                map_kd,
                name=mname,
                category=category,
                roughness=float(entry["roughness"]),  # type: ignore[arg-type]
                metallic=float(entry["metallic"]),  # type: ignore[arg-type]
                pattern_scale=pattern_scale,
                color_rgb=entry["color"],  # type: ignore[arg-type]
                config_dir=config_dir,
            )
        else:
            mat_id = _unique_user_id(mname, root)
            mat_dir = root / mat_id
            col = entry["color"]
            preset = MaterialPreset(
                id=mat_id,
                name=mname,
                category=category,
                style="brushed_metal" if float(entry["metallic"]) >= 0.45 else "solid",  # type: ignore[arg-type]
                color_rgb=col,  # type: ignore[arg-type]
                roughness=float(entry["roughness"]),  # type: ignore[arg-type]
                metallic=float(entry["metallic"]),  # type: ignore[arg-type]
                pattern_scale=max(0.05, min(25.0, float(pattern_scale))),
                albedo_texture_path="",
                source=f"Imported MTL ({src.name})",
                description=f"Imported from {src.name}",
            )
            _write_user_material_json(mat_dir, preset)
        imported.append(preset)
    return imported


def delete_user_material(mat_id: str, config_dir: str | Path | None = None) -> bool:
    """Remove a user-imported material directory by ID; returns True if deleted."""
    root = get_user_materials_dir(config_dir)
    target = root / _slugify(mat_id)
    if target.is_dir():
        shutil.rmtree(target)
        return True
    exact = root / mat_id
    if exact.is_dir():
        shutil.rmtree(exact)
        return True
    return False


def _decode_png_pure_python(raw: bytes) -> tuple[int, int, bytes]:
    """Decode uncompressed/filtered 8-bit RGB or RGBA PNG without external imaging libs."""
    if not raw.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Not a valid PNG header")
    pos = 8
    width = 0
    height = 0
    bit_depth = 0
    color_type = 0
    idat_parts: list[bytes] = []
    while pos + 8 <= len(raw):
        end_len = pos + 4
        length = struct.unpack("!I", raw[pos:end_len])[0]
        end_tag = pos + 8
        tag = raw[end_len:end_tag]
        end_data = end_tag + length
        data = raw[end_tag:end_data]
        pos += 12 + length
        if tag == b"IHDR" and len(data) >= 13:
            width, height, bit_depth, color_type, _c, _f, interlace = struct.unpack(
                "!IIBBBBB", data[:13]
            )
            if bit_depth != 8 or interlace != 0 or color_type not in (2, 6):
                raise ValueError("Pure-Python PNG fallback supports 8-bit non-interlaced RGB/RGBA")
        elif tag == b"IDAT":
            idat_parts.append(data)
        elif tag == b"IEND":
            break
    if width <= 0 or height <= 0 or not idat_parts:
        raise ValueError("Missing PNG IHDR/IDAT data")
    bpp = 4 if color_type == 6 else 3
    stride = width * bpp
    decompressed = zlib.decompress(b"".join(idat_parts))
    if len(decompressed) < height * (stride + 1):
        raise ValueError("Truncated PNG scanlines")
    rgba = bytearray(width * height * 4)
    prev = bytes(stride)
    in_off = 0
    for y in range(height):
        ftype = decompressed[in_off]
        in_off += 1
        row_end = in_off + stride
        row = bytearray(decompressed[in_off:row_end])
        in_off += stride
        if ftype == 1:
            for i in range(bpp, stride):
                row[i] = (row[i] + row[i - bpp]) & 0xFF
        elif ftype == 2:
            for i in range(stride):
                row[i] = (row[i] + prev[i]) & 0xFF
        elif ftype == 3:
            for i in range(stride):
                a = row[i - bpp] if i >= bpp else 0
                row[i] = (row[i] + ((a + prev[i]) >> 1)) & 0xFF
        elif ftype == 4:
            for i in range(stride):
                a = row[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                row[i] = (row[i] + pr) & 0xFF
        prev = bytes(row)
        out_off = y * width * 4
        if bpp == 4:
            out_end = out_off + width * 4
            rgba[out_off:out_end] = row
        else:
            for x in range(width):
                s = x * 3
                d = out_off + x * 4
                rgba[d] = row[s]
                rgba[d + 1] = row[s + 1]
                rgba[d + 2] = row[s + 2]
                rgba[d + 3] = 255
    return width, height, bytes(rgba)


def decode_texture_rgba(
    image_path: str | Path, max_dim: int = 1024
) -> tuple[int, int, bytes]:
    """Decode an image file into tightly packed RGBA8 bytes bounded by ``max_dim``."""
    src = Path(image_path)
    if not src.is_file():
        raise FileNotFoundError(f"Texture not found: {src}")
    try:
        from PIL import Image  # type: ignore

        with Image.open(src) as img:
            conv = img.convert("RGBA")
            w, h = conv.size
            if max(w, h) > max_dim:
                scale = max_dim / float(max(w, h))
                conv = conv.resize(
                    (max(1, int(round(w * scale))), max(1, int(round(h * scale)))),
                    Image.Resampling.LANCZOS,
                )
            return conv.size[0], conv.size[1], conv.tobytes()
    except ImportError:
        pass

    try:
        import gi

        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf

        pb = GdkPixbuf.Pixbuf.new_from_file(str(src))
        if not pb.get_has_alpha():
            pb = pb.add_alpha(False, 0, 0, 0)
        w, h = pb.get_width(), pb.get_height()
        if max(w, h) > max_dim:
            scale = max_dim / float(max(w, h))
            pb = pb.scale_simple(
                max(1, int(round(w * scale))),
                max(1, int(round(h * scale))),
                GdkPixbuf.InterpType.BILINEAR,
            )
            w, h = pb.get_width(), pb.get_height()
        rs = pb.get_rowstride()
        px = pb.get_pixels()
        if rs == w * 4:
            return w, h, bytes(px[: w * h * 4])
        out = bytearray(w * h * 4)
        row_bytes = w * 4
        for row_idx in range(h):
            dst0 = row_idx * row_bytes
            src0 = row_idx * rs
            out[dst0:dst0 + row_bytes] = px[src0:src0 + row_bytes]
        return w, h, bytes(out)
    except (ImportError, ValueError, OSError):
        pass

    return _decode_png_pure_python(src.read_bytes())


def resolve_material_override(
    override_dict: dict[str, object],
    config_dir: str | Path | None = None,
) -> tuple[MaterialOverrideKwargs, str | None]:
    """Resolve one per-slot material override dict into ``MaterialOverrideIR`` kwargs + texture path.

    Supports referencing a built-in or user-imported ``preset`` ID plus optional explicit tweaks
    (``color``, ``roughness``, ``metallic``, ``style``, ``pattern_scale``, ``texture_id``).
    """
    resolved: MaterialOverrideKwargs = {}
    tex_path: str | None = None

    preset_id = str(override_dict.get("preset") or "").strip()
    if preset_id:
        all_mats = get_all_materials(config_dir)
        preset = all_mats.get(preset_id)
        if preset is not None:
            resolved["color"] = (
                float(preset.color_rgb[0]),
                float(preset.color_rgb[1]),
                float(preset.color_rgb[2]),
            )
            resolved["roughness"] = float(preset.roughness)
            resolved["metallic"] = float(preset.metallic)
            resolved["style"] = preset.style
            resolved["pattern_scale"] = float(preset.pattern_scale)
            if preset.albedo_texture_path:
                tex_path = preset.albedo_texture_path
                resolved["texture_id"] = f"mat_{preset.id}"

    raw_col = override_dict.get("color")
    if isinstance(raw_col, (list, tuple)) and len(raw_col) >= 3:
        resolved["color"] = (
            max(0.0, min(1.0, float(raw_col[0]))),
            max(0.0, min(1.0, float(raw_col[1]))),
            max(0.0, min(1.0, float(raw_col[2]))),
        )
    if override_dict.get("roughness") is not None:
        resolved["roughness"] = max(0.04, min(1.0, _as_float(override_dict["roughness"], 0.55)))
    if override_dict.get("metallic") is not None:
        resolved["metallic"] = max(0.0, min(1.0, _as_float(override_dict["metallic"], 0.0)))
    if override_dict.get("style"):
        resolved["style"] = str(override_dict["style"])
    if override_dict.get("pattern_scale") is not None:
        resolved["pattern_scale"] = max(
            0.05, min(25.0, _as_float(override_dict["pattern_scale"], 1.0))
        )
    if override_dict.get("texture_path"):
        cand_tex = str(override_dict["texture_path"]).strip()
        if cand_tex:
            tex_path = cand_tex
            resolved["texture_id"] = str(
                override_dict.get("texture_id") or f"tex_{Path(cand_tex).stem}"
            )
    elif override_dict.get("texture_id") is not None:
        resolved["texture_id"] = str(override_dict["texture_id"])

    return resolved, tex_path
