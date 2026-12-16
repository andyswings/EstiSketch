"""Sculpted Blender 5.3 generators for kitchen & laundry appliances."""

from __future__ import annotations

from pathlib import Path

from common_materials import get_material
from common_mesh import (
    add_beveled_box,
    add_curved_tube,
    add_lathe,
    finalize_and_export_glb,
    reset_scene,
)


def gen_refrigerator(out_path: Path, variant: str = "standard") -> None:
    reset_scene()
    steel = get_material("StainlessSteel")
    chrome = get_material("Chrome")
    dark = get_material("DarkGlass")
    glass = get_material("Glass")
    objs = []

    if variant == "wine":
        w, d, h = 0.6096, 0.6096, 0.876
        objs.append(add_beveled_box("Body", (0.0, 0.02, h * 0.5), (w, d - 0.04, h), bevel=0.012, mat=get_material("MatteBlack")))
        objs.append(add_beveled_box("DoorFrame", (0.0, -d * 0.5 + 0.022, h * 0.5), (w - 0.01, 0.04, h - 0.02), bevel=0.010, mat=steel))
        objs.append(add_beveled_box("GlassDoor", (0.0, -d * 0.5 + 0.004, h * 0.5), (w - 0.11, 0.016, h - 0.14), bevel=0.004, mat=glass))
        for sz in (0.20, 0.34, 0.48, 0.62, 0.74):
            objs.append(add_beveled_box("Rack", (0.0, 0.0, sz), (w - 0.14, d - 0.16, 0.018), bevel=0.004, mat=get_material("PrimaryWood")))
        objs.append(add_curved_tube("Handle", [(-w * 0.40, -d * 0.5 - 0.024, h * 0.18), (-w * 0.40, -d * 0.5 - 0.024, h * 0.82)], radius=0.012, mat=chrome))
        target = (w, d, h)
    elif variant == "french_door":
        w, d, h = 0.9144, 0.8128, 1.778
        objs.append(add_beveled_box("Cabinet", (0.0, 0.03, h * 0.5), (w, d - 0.07, h), bevel=0.016, mat=steel))
        fz_h = 0.52
        objs.append(add_beveled_box("FreezerDrawer", (0.0, -d * 0.5 + 0.035, fz_h * 0.5 + 0.01), (w - 0.012, 0.06, fz_h), bevel=0.016, mat=steel))
        objs.append(add_curved_tube("FreezerHandle", [(-0.34, -d * 0.5 - 0.028, fz_h - 0.08), (0.34, -d * 0.5 - 0.028, fz_h - 0.08)], radius=0.014, mat=chrome))
        upper_z = fz_h + 0.02 + (h - fz_h - 0.03) * 0.5
        upper_h = h - fz_h - 0.03
        for sign in (-1.0, 1.0):
            dx = sign * (w * 0.25)
            objs.append(add_beveled_box(f"Door{sign}", (dx, -d * 0.5 + 0.035, upper_z), (w * 0.49, 0.06, upper_h), bevel=0.016, mat=steel))
            hx = sign * 0.06
            objs.append(add_curved_tube(f"Handle{sign}", [(hx, -d * 0.5 - 0.028, fz_h + 0.14), (hx, -d * 0.5 - 0.028, h - 0.14)], radius=0.014, mat=chrome))
        objs.append(add_beveled_box("WaterDispenser", (-w * 0.25, -d * 0.5 + 0.004, 1.15), (0.20, 0.014, 0.30), bevel=0.008, mat=dark))
        target = (w, d, h)
    else:
        w, d, h = 0.9144, 0.762, 1.778
        objs.append(add_beveled_box("Carcass", (0.0, 0.03, h * 0.5), (w, d - 0.07, h), bevel=0.016, mat=steel))
        for sign in (-1.0, 1.0):
            objs.append(add_beveled_box(f"Door{sign}", (sign * w * 0.25, -d * 0.5 + 0.035, h * 0.5), (w * 0.49, 0.06, h - 0.02), bevel=0.016, mat=steel))
            objs.append(add_curved_tube(f"Handle{sign}", [(sign * 0.06, -d * 0.5 - 0.028, 0.45), (sign * 0.06, -d * 0.5 - 0.028, h - 0.20)], radius=0.014, mat=chrome))
        objs.append(add_beveled_box("IceRecess", (-w * 0.25, -d * 0.5 + 0.004, 1.12), (0.18, 0.014, 0.28), bevel=0.008, mat=dark))
        target = (w, d, h)

    finalize_and_export_glb(objs, out_path, target_size_m=target)


def gen_range(out_path: Path, pro_48: bool = False) -> None:
    reset_scene()
    steel = get_material("StainlessSteel")
    dark = get_material("DarkGlass")
    chrome = get_material("Chrome")
    matte = get_material("MatteBlack")
    objs = []

    if pro_48:
        w, d, cook_h, back_h = 1.2192, 0.6858, 0.9144, 1.06
        objs.append(add_beveled_box("Chassis", (0.0, 0.0, cook_h * 0.5), (w, d, cook_h), bevel=0.014, mat=steel))
        objs.append(add_beveled_box("Cooktop", (0.0, -0.01, cook_h + 0.006), (w - 0.02, d - 0.08, 0.020), bevel=0.006, mat=dark))
        objs.append(add_beveled_box("Backguard", (0.0, d * 0.5 - 0.035, (cook_h + back_h) * 0.5), (w, 0.07, back_h - cook_h + 0.02), bevel=0.012, mat=steel))
        for ox in (-0.24, 0.24):
            objs.append(add_beveled_box("OvenWindow", (ox, -d * 0.5 + 0.006, 0.44), (w * 0.40, 0.02, 0.32), bevel=0.008, mat=dark))
            objs.append(add_curved_tube("DoorBar", [(ox - 0.22, -d * 0.5 - 0.032, 0.64), (ox + 0.22, -d * 0.5 - 0.032, 0.64)], radius=0.013, mat=chrome))
        for bx in (-0.42, -0.14, 0.14, 0.42):
            for by in (-0.16, 0.14):
                objs.append(add_lathe("Grate", [(0.095, cook_h + 0.014), (0.095, cook_h + 0.032), (0.055, cook_h + 0.032)], segments=12, center=(bx, by, 0.0), mat=matte))
        target = None
    else:
        # Exact 0.9144m cooktop height matching base_cabinet countertops + rear control backguard > 1.05m
        w, d, cook_h, back_h = 0.762, 0.6604, 0.9144, 1.08
        objs.append(add_beveled_box("Chassis", (0.0, 0.021, cook_h * 0.5), (w, d - 0.042, cook_h), bevel=0.014, mat=steel))
        objs.append(add_beveled_box("CooktopDeck", (0.0, 0.0, cook_h + 0.005), (w - 0.03, d - 0.12, 0.018), bevel=0.006, mat=dark))
        objs.append(add_beveled_box("Backguard", (0.0, d * 0.5 - 0.04, (cook_h + back_h) * 0.5), (w, 0.08, back_h - cook_h + 0.02), bevel=0.014, mat=steel))
        objs.append(add_beveled_box("OvenWindow", (0.0, -d * 0.5 + 0.048, 0.50), (w * 0.72, 0.02, 0.34), bevel=0.008, mat=dark))
        objs.append(add_curved_tube("DoorHandle", [(-0.28, -d * 0.5 + 0.012, 0.74), (0.28, -d * 0.5 + 0.012, 0.74)], radius=0.012, mat=chrome))
        for bx in (-0.19, 0.19):
            for by in (-0.13, 0.14):
                objs.append(add_lathe("Burner", [(0.085, cook_h + 0.013), (0.085, cook_h + 0.026)], segments=14, center=(bx, by, 0.0), mat=matte))
        for kx in (-0.26, -0.14, 0.14, 0.26):
            objs.append(add_lathe("Knob", [(0.022, 0.0), (0.020, 0.024)], segments=10, center=(kx, d * 0.5 - 0.085, 1.00), mat=chrome))
        target = None

    finalize_and_export_glb(objs, out_path, target_size_m=target)


def gen_cooktop(out_path: Path) -> None:
    reset_scene()
    steel = get_material("StainlessSteel")
    dark = get_material("DarkGlass")
    matte = get_material("MatteBlack")
    objs = [
        add_beveled_box("Frame", (0.0, 0.0, 0.035), (0.762, 0.533, 0.07), bevel=0.010, mat=steel),
        add_beveled_box("CeramicTop", (0.0, 0.0, 0.072), (0.74, 0.51, 0.014), bevel=0.006, mat=dark),
    ]
    for bx, by in ((-0.20, -0.10), (0.20, -0.10), (-0.18, 0.12), (0.18, 0.12)):
        objs.append(add_lathe("BurnerRing", [(0.085, 0.078), (0.085, 0.092)], segments=16, center=(bx, by, 0.0), mat=matte))
    finalize_and_export_glb(objs, out_path, target_size_m=(0.762, 0.5334, 0.1016))


def gen_wall_oven(out_path: Path, double: bool = False) -> None:
    reset_scene()
    steel = get_material("StainlessSteel")
    dark = get_material("DarkGlass")
    chrome = get_material("Chrome")
    h = 1.28 if double else 0.72
    w, d = 0.762, 0.6096
    objs = [
        add_beveled_box("OvenBox", (0.0, 0.0, h * 0.5), (w, d, h), bevel=0.014, mat=steel),
        add_beveled_box("ControlDisplay", (0.0, -d * 0.5 + 0.006, h - 0.07), (w - 0.08, 0.018, 0.09), bevel=0.005, mat=dark),
    ]
    cavities = (0.32, 0.84) if double else (0.32,)
    for cz in cavities:
        objs.append(add_beveled_box(f"Window{cz}", (0.0, -d * 0.5 + 0.006, cz), (w - 0.14, 0.02, 0.30), bevel=0.008, mat=dark))
        objs.append(add_curved_tube(f"Bar{cz}", [(-0.28, -d * 0.5 - 0.026, cz + 0.19), (0.28, -d * 0.5 - 0.026, cz + 0.19)], radius=0.011, mat=chrome))
    finalize_and_export_glb(objs, out_path, target_size_m=(w, d, h))


def gen_dishwasher(out_path: Path) -> None:
    reset_scene()
    steel = get_material("StainlessSteel")
    dark = get_material("DarkGlass")
    chrome = get_material("Chrome")
    w, d, h = 0.6096, 0.6096, 0.8636
    objs = [
        add_beveled_box("Tub", (0.0, 0.02, h * 0.5), (w, d - 0.04, h), bevel=0.012, mat=steel),
        add_beveled_box("FrontDoor", (0.0, -d * 0.5 + 0.025, h * 0.5 + 0.03), (w - 0.01, 0.04, h - 0.09), bevel=0.012, mat=steel),
        add_beveled_box("TopConsole", (0.0, -d * 0.5 + 0.010, h - 0.05), (w - 0.06, 0.02, 0.055), bevel=0.005, mat=dark),
        add_curved_tube("Handle", [(-0.22, -d * 0.5 - 0.024, h - 0.14), (0.22, -d * 0.5 - 0.024, h - 0.14)], radius=0.011, mat=chrome),
    ]
    finalize_and_export_glb(objs, out_path, target_size_m=(w, d, h))


def gen_range_hood(out_path: Path, variant: str = "under") -> None:
    reset_scene()
    steel = get_material("StainlessSteel")
    light = get_material("LightDiffuser")
    objs = []
    if variant == "chimney":
        objs.append(add_beveled_box("Canopy", (0.0, 0.0, 0.09), (0.90, 0.52, 0.12), bevel=0.016, mat=steel))
        objs.append(add_beveled_box("ChimneyFlue", (0.0, 0.12, 0.48), (0.28, 0.24, 0.72), bevel=0.010, mat=steel))
        objs.append(add_beveled_box("TaskLight", (0.0, 0.05, 0.02), (0.62, 0.28, 0.02), bevel=0.004, mat=light))
        target = (0.9144, 0.5334, 0.84)
    elif variant == "island":
        objs.append(add_beveled_box("IslandCanopy", (0.0, 0.0, 0.08), (1.06, 0.64, 0.11), bevel=0.018, mat=steel))
        objs.append(add_beveled_box("CenterDuct", (0.0, 0.0, 0.48), (0.32, 0.28, 0.72), bevel=0.010, mat=steel))
        objs.append(add_beveled_box("TaskLight", (0.0, 0.0, 0.02), (0.76, 0.36, 0.02), bevel=0.004, mat=light))
        target = (1.0668, 0.6604, 0.84)
    else:
        objs.append(add_beveled_box("SlopedVisor", (0.0, 0.0, 0.10), (0.76, 0.46, 0.16), bevel=0.020, mat=steel))
        objs.append(add_beveled_box("TaskLight", (0.0, 0.05, 0.015), (0.54, 0.26, 0.02), bevel=0.004, mat=light))
        target = (0.762, 0.4572, 0.2032)
    finalize_and_export_glb(objs, out_path, target_size_m=target)


def gen_microwave(out_path: Path) -> None:
    reset_scene()
    steel = get_material("StainlessSteel")
    dark = get_material("DarkGlass")
    chrome = get_material("Chrome")
    objs = [
        add_beveled_box("Shell", (0.0, 0.0, 0.17), (0.76, 0.38, 0.34), bevel=0.012, mat=steel),
        add_beveled_box("DoorGlass", (-0.07, -0.19, 0.17), (0.48, 0.018, 0.24), bevel=0.008, mat=dark),
        add_beveled_box("Keypad", (0.26, -0.19, 0.17), (0.14, 0.018, 0.24), bevel=0.005, mat=dark),
        add_curved_tube("DoorHandle", [(0.15, -0.215, 0.08), (0.15, -0.215, 0.26)], radius=0.009, mat=chrome),
    ]
    finalize_and_export_glb(objs, out_path, target_size_m=(0.762, 0.381, 0.3556))


def gen_laundry(out_path: Path, variant: str = "washer") -> None:
    reset_scene()
    body = get_material("Body", hex_override="#F3F2EE")
    chrome = get_material("Chrome")
    dark = get_material("DarkGlass")
    objs = []
    if variant == "stacked":
        w, d, h = 0.6858, 0.762, 1.905
        objs.append(add_beveled_box("LowerUnit", (0.0, 0.0, 0.48), (w, d, 0.94), bevel=0.018, mat=body))
        objs.append(add_beveled_box("UpperUnit", (0.0, 0.0, 1.43), (w, d, 0.94), bevel=0.018, mat=body))
        for dz in (0.46, 1.41):
            ring = add_lathe("DrumRing", [(0.23, 0.0), (0.24, 0.03), (0.19, 0.045)], segments=24, mat=chrome)
            ring.rotation_euler = (1.5708, 0.0, 0.0)
            ring.location = (0.0, -d * 0.5 + 0.02, dz)
            objs.append(ring)
            glass_drum = add_lathe("GlassDrum", [(0.18, 0.0), (0.18, 0.03)], segments=20, mat=dark)
            glass_drum.rotation_euler = (1.5708, 0.0, 0.0)
            glass_drum.location = (0.0, -d * 0.5 + 0.015, dz)
            objs.append(glass_drum)
        objs.append(add_beveled_box("CenterConsole", (0.0, -d * 0.5 + 0.006, 0.96), (w - 0.10, 0.02, 0.09), bevel=0.006, mat=dark))
        target = (w, d, h)
    else:
        w, d, h = 0.6858, 0.762, 0.9652
        objs.append(add_beveled_box("Cabinet", (0.0, 0.0, h * 0.5), (w, d, h), bevel=0.020, mat=body))
        objs.append(add_beveled_box("Display", (0.0, -d * 0.5 + 0.006, h - 0.08), (w - 0.12, 0.02, 0.09), bevel=0.006, mat=dark))
        objs.append(add_lathe("Dial", [(0.028, 0.0), (0.026, 0.025)], segments=16, center=(0.0, -d * 0.5 - 0.008, h - 0.08), mat=chrome))
        objs[-1].rotation_euler = (1.5708, 0.0, 0.0)
        ring = add_lathe("Porthole", [(0.23, 0.0), (0.24, 0.03), (0.19, 0.045)], segments=24, mat=chrome)
        ring.rotation_euler = (1.5708, 0.0, 0.0)
        ring.location = (0.0, -d * 0.5 + 0.02, 0.44)
        objs.append(ring)
        lens = add_lathe("DoorWindow", [(0.18, 0.0), (0.18, 0.03)], segments=20, mat=dark)
        lens.rotation_euler = (1.5708, 0.0, 0.0)
        lens.location = (0.0, -d * 0.5 + 0.015, 0.44)
        objs.append(lens)
        target = (w, d, h)
    finalize_and_export_glb(objs, out_path, target_size_m=target)


def gen_chest_freezer(out_path: Path) -> None:
    reset_scene()
    body = get_material("Body", hex_override="#F0EFEA")
    chrome = get_material("Chrome")
    objs = [
        add_beveled_box("ChestBody", (0.0, 0.0, 0.40), (1.06, 0.66, 0.78), bevel=0.018, mat=body),
        add_beveled_box("TopLid", (0.0, 0.0, 0.82), (1.08, 0.68, 0.07), bevel=0.016, mat=body),
        add_curved_tube("LidHandle", [(-0.18, -0.355, 0.82), (0.18, -0.355, 0.82)], radius=0.012, mat=chrome),
    ]
    finalize_and_export_glb(objs, out_path, target_size_m=(1.0668, 0.6858, 0.8636))


def generate_all(assets_root: Path) -> list[str]:
    """Generate all 17 sculpted kitchen & laundry appliance `.glb` assets."""
    out_dir = assets_root / "appliances"
    specs = [
        ("refrigerator", lambda p: gen_refrigerator(p, "standard")),
        ("refrigerator_french_door", lambda p: gen_refrigerator(p, "french_door")),
        ("refrigerator_wine_cooler", lambda p: gen_refrigerator(p, "wine")),
        ("range_stove", lambda p: gen_range(p, pro_48=False)),
        ("range_48_pro", lambda p: gen_range(p, pro_48=True)),
        ("cooktop", gen_cooktop),
        ("wall_oven", lambda p: gen_wall_oven(p, double=False)),
        ("double_wall_oven", lambda p: gen_wall_oven(p, double=True)),
        ("dishwasher", gen_dishwasher),
        ("range_hood", lambda p: gen_range_hood(p, "under")),
        ("range_hood_chimney", lambda p: gen_range_hood(p, "chimney")),
        ("range_hood_island", lambda p: gen_range_hood(p, "island")),
        ("microwave", gen_microwave),
        ("washer", lambda p: gen_laundry(p, "washer")),
        ("dryer", lambda p: gen_laundry(p, "dryer")),
        ("washer_dryer_stacked", lambda p: gen_laundry(p, "stacked")),
        ("chest_freezer", gen_chest_freezer),
    ]
    built: list[str] = []
    for name, fn in specs:
        fn(out_dir / f"{name}.glb")
        built.append(name)
    return built
