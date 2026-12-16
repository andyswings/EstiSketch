"""Sculpted Blender 5.3 generators for lighting, interior decor, patio, garage vehicles & trees."""

from __future__ import annotations

import math
from pathlib import Path

from common_materials import get_material
from common_mesh import (
    add_beveled_box,
    add_cushion,
    add_curved_tube,
    add_dome,
    add_lathe,
    add_stadium_shell,
    add_tapered_leg,
    finalize_and_export_glb,
    reset_scene,
)


def gen_lamp(out_path: Path, floor_lamp: bool = False) -> None:
    reset_scene()
    brass = get_material("BrassHardware")
    shade = get_material("LightDiffuser")
    objs = []
    if floor_lamp:
        h = 1.58
        objs.append(add_lathe("Base", [(0.16, 0.0), (0.14, 0.025), (0.04, 0.04)], segments=22, mat=brass))
        objs.append(add_lathe("Stem", [(0.014, 0.03), (0.012, h - 0.30)], segments=12, mat=brass))
        objs.append(add_lathe("Shade", [(0.22, h - 0.32), (0.16, h)], segments=24, cap_top=True, cap_bottom=False, mat=shade))
        target = (0.44, 0.44, h)
    else:
        h = 0.56
        objs.append(add_lathe("CeramicBase", [(0.08, 0.0), (0.11, 0.12), (0.09, 0.24), (0.04, 0.32)], segments=20, mat=get_material("Terracotta")))
        objs.append(add_lathe("Neck", [(0.015, 0.31), (0.014, 0.36)], segments=12, mat=brass))
        objs.append(add_lathe("Shade", [(0.18, 0.34), (0.13, h)], segments=22, cap_top=True, cap_bottom=False, mat=shade))
        target = (0.36, 0.36, h)
    finalize_and_export_glb(objs, out_path, target_size_m=target)


def gen_chandelier(out_path: Path, variant: str = "round") -> None:
    reset_scene()
    brass = get_material("BrassHardware")
    glass = get_material("LightDiffuser")
    objs = []
    if variant == "linear":
        objs.append(add_beveled_box("Canopy", (0.0, 0.0, 0.72), (0.60, 0.10, 0.03), bevel=0.008, mat=brass))
        for sx in (-0.24, 0.24):
            objs.append(add_lathe("Rod", [(0.008, 0.14), (0.008, 0.72)], segments=8, center=(sx, 0.0, 0.0), mat=brass))
        objs.append(add_curved_tube("LinearBeam", [(-0.56, 0.0, 0.14), (0.56, 0.0, 0.14)], radius=0.014, mat=brass))
        for gx in (-0.48, -0.16, 0.16, 0.48):
            objs.append(add_dome("Globe", (gx, 0.0, 0.20), (0.07, 0.07, 0.07), u_segs=14, v_segs=8, mat=glass))
        target = (1.22, 0.24, 0.74)
    elif variant == "pendant":
        objs.append(add_lathe("Canopy", [(0.06, 0.72), (0.04, 0.74)], segments=14, mat=brass))
        objs.append(add_lathe("Cord", [(0.006, 0.26), (0.006, 0.73)], segments=8, mat=brass))
        objs.append(add_lathe("DomeShade", [(0.20, 0.04), (0.17, 0.18), (0.05, 0.27)], segments=24, cap_bottom=False, mat=glass))
        target = (0.40, 0.40, 0.74)
    elif variant == "flush":
        objs.append(add_lathe("Bezel", [(0.19, 0.07), (0.195, 0.11), (0.17, 0.12)], segments=22, mat=brass))
        objs.append(add_dome("Diffuser", (0.0, 0.0, 0.06), (0.175, 0.175, 0.06), u_segs=20, v_segs=8, mat=glass))
        target = (0.38, 0.38, 0.12)
    else:  # chandelier_round
        objs.append(add_lathe("Canopy", [(0.07, 0.72), (0.05, 0.75)], segments=16, mat=brass))
        objs.append(add_lathe("CenterStem", [(0.012, 0.12), (0.012, 0.73)], segments=10, mat=brass))
        for i in range(6):
            ang = i * (2.0 * math.pi / 6.0)
            ax, ay = 0.32 * math.cos(ang), 0.32 * math.sin(ang)
            objs.append(add_curved_tube(f"Arm{i}", [(0.0, 0.0, 0.16), (ax * 0.55, ay * 0.55, 0.08), (ax, ay, 0.20)], radius=0.008, mat=brass))
            objs.append(add_dome(f"Bulb{i}", (ax, ay, 0.26), (0.055, 0.055, 0.055), u_segs=14, v_segs=8, mat=glass))
        target = (0.76, 0.76, 0.75)
    finalize_and_export_glb(objs, out_path, target_size_m=target)


def gen_plant(out_path: Path, variant: str = "small") -> None:
    reset_scene()
    pot = get_material("Terracotta")
    soil = get_material("Soil")
    leaf = get_material("Foliage")
    wood = get_material("AccentWood")
    objs = []
    if variant == "monstera":
        objs.append(add_lathe("Planter", [(0.16, 0.0), (0.21, 0.36), (0.22, 0.39), (0.19, 0.39)], segments=20, mat=pot))
        objs.append(add_lathe("Soil", [(0.18, 0.35), (0.18, 0.36)], segments=14, mat=soil))
        for i in range(7):
            ang = i * (2.0 * math.pi / 7.0)
            r = 0.24 + (i % 2) * 0.10
            lz = 0.56 + (i % 3) * 0.16
            lx, ly = r * math.cos(ang), r * math.sin(ang)
            objs.append(add_curved_tube(f"Stem{i}", [(0.0, 0.0, 0.34), (lx * 0.55, ly * 0.55, lz - 0.06), (lx, ly, lz)], radius=0.008, mat=leaf))
            frond = add_dome(f"Leaf{i}", (lx, ly, lz), (0.16, 0.11, 0.015), u_segs=12, v_segs=6, mat=leaf)
            frond.rotation_euler = (0.35 * math.sin(ang), -0.35 * math.cos(ang), ang)
            objs.append(frond)
        target = (0.76, 0.76, 1.05)
    elif variant == "tall":
        objs.append(add_lathe("Planter", [(0.16, 0.0), (0.22, 0.42)], segments=20, mat=pot))
        objs.append(add_lathe("Soil", [(0.19, 0.38), (0.19, 0.39)], segments=14, mat=soil))
        objs.append(add_curved_tube("Trunk", [(0.0, 0.0, 0.36), (0.04, -0.02, 0.86), (-0.02, 0.02, 1.32)], radius=0.022, mat=wood))
        for cx, cy, cz, rx in ((0.0, 0.0, 1.38, 0.26), (-0.16, 0.10, 1.15, 0.20), (0.16, -0.10, 1.22, 0.21), (0.04, 0.16, 1.28, 0.19)):
            objs.append(add_dome("CanopyCluster", (cx, cy, cz), (rx, rx * 0.9, rx * 0.72), u_segs=14, v_segs=8, mat=leaf))
        target = (0.72, 0.72, 1.65)
    else:  # small potted plant
        objs.append(add_lathe("Pot", [(0.10, 0.0), (0.14, 0.22)], segments=18, mat=pot))
        objs.append(add_lathe("Soil", [(0.12, 0.19), (0.12, 0.20)], segments=12, mat=soil))
        for i in range(5):
            ang = i * (2.0 * math.pi / 5.0)
            objs.append(add_dome(f"LeafCluster{i}", (0.10 * math.cos(ang), 0.10 * math.sin(ang), 0.31 + (i % 2) * 0.05), (0.11, 0.08, 0.09), u_segs=12, v_segs=7, mat=leaf))
        target = (0.36, 0.36, 0.44)
    finalize_and_export_glb(objs, out_path, target_size_m=target)


def gen_piano_upright(out_path: Path) -> None:
    reset_scene()
    wood = get_material("AccentWood", hex_override="#2B211C")
    keys_w = get_material("Porcelain")
    keys_b = get_material("MatteBlack")
    brass = get_material("BrassHardware")
    w, d, h = 1.48, 0.61, 1.18
    objs = [
        add_beveled_box("UpperCabinet", (0.0, 0.08, h * 0.5), (w, d * 0.66, h), bevel=0.016, mat=wood),
        add_beveled_box("KeyBed", (0.0, -0.06, 0.70), (w - 0.02, d * 0.92, 0.10), bevel=0.012, mat=wood),
        add_beveled_box("WhiteKeys", (0.0, -d * 0.5 + 0.07, 0.76), (w - 0.14, 0.14, 0.03), bevel=0.004, mat=keys_w),
    ]
    for kx in (-0.42, -0.32, -0.18, -0.08, 0.02, 0.16, 0.26, 0.40):
        objs.append(add_beveled_box("BlackKey", (kx, -d * 0.5 + 0.10, 0.78), (0.018, 0.08, 0.022), bevel=0.002, mat=keys_b))
    for px in (-0.06, 0.0, 0.06):
        objs.append(add_beveled_box("Pedal", (px, -0.08, 0.04), (0.026, 0.08, 0.02), bevel=0.004, mat=brass))
    finalize_and_export_glb(objs, out_path, target_size_m=(w, d, h))


def gen_mirror_or_art(out_path: Path, is_mirror: bool = True) -> None:
    reset_scene()
    frame = get_material("BrassHardware" if is_mirror else "AccentWood")
    objs = []
    if is_mirror:
        rim = add_lathe("RoundFrame", [(0.42, 0.0), (0.44, 0.0), (0.44, 0.035), (0.42, 0.035)], segments=32, cap_top=False, cap_bottom=False, mat=frame)
        rim.rotation_euler = (1.5708, 0.0, 0.0)
        objs.append(rim)
        glass = add_lathe("MirrorPlate", [(0.42, 0.005), (0.42, 0.025)], segments=32, mat=get_material("Glass"))
        glass.rotation_euler = (1.5708, 0.0, 0.0)
        objs.append(glass)
        target = (0.88, 0.04, 0.88)
    else:
        objs.append(add_beveled_box("ArtFrame", (0.0, 0.0, 0.46), (1.10, 0.04, 0.84), bevel=0.008, mat=frame))
        objs.append(add_beveled_box("MatBoard", (0.0, -0.014, 0.46), (0.98, 0.02, 0.72), bevel=0.004, mat=get_material("Bedding")))
        objs.append(add_beveled_box("Canvas", (0.0, -0.020, 0.46), (0.76, 0.02, 0.52), bevel=0.003, mat=get_material("Upholstery")))
        target = (1.12, 0.045, 0.86)
    finalize_and_export_glb(objs, out_path, target_size_m=target)


def gen_coat_rack_or_bench(out_path: Path, is_rack: bool = True) -> None:
    reset_scene()
    wood = get_material("PrimaryWood")
    brass = get_material("BrassHardware")
    objs = []
    if is_rack:
        objs.append(add_lathe("BaseRing", [(0.22, 0.0), (0.20, 0.03), (0.05, 0.05)], segments=20, mat=wood))
        objs.append(add_lathe("Pole", [(0.026, 0.04), (0.020, 1.72)], segments=14, mat=wood))
        for i in range(4):
            ang = i * (math.pi * 0.5)
            objs.append(add_curved_tube(f"Hook{i}", [(0.0, 0.0, 1.54), (0.09 * math.cos(ang), 0.09 * math.sin(ang), 1.66)], radius=0.010, mat=brass))
        target = (0.44, 0.44, 1.74)
    else:  # bench_entryway
        w, d, h = 1.22, 0.42, 0.46
        for sx in (-w * 0.42, w * 0.42):
            for sy in (-d * 0.40, d * 0.40):
                objs.append(add_tapered_leg("Leg", (sx, sy, 0.0), (sx, sy, 0.34), r_bot=0.015, r_top=0.026, mat=wood))
        objs.append(add_beveled_box("SlattedShelf", (0.0, 0.0, 0.14), (w - 0.10, d - 0.08, 0.022), bevel=0.006, mat=wood))
        objs.append(add_cushion("SeatCushion", (0.0, 0.0, 0.39), (w, d, 0.11), crown=0.022, mat=get_material("Upholstery")))
        target = (w, d, h)
    finalize_and_export_glb(objs, out_path, target_size_m=target)


def gen_patio(out_path: Path, variant: str = "lounge") -> None:
    reset_scene()
    wood = get_material("PrimaryWood")
    cush = get_material("Cushion")
    shade = get_material("Bedding")
    metal = get_material("MatteBlack")
    objs = []
    if variant == "lounge":
        w, d, h = 0.76, 1.92, 0.84
        for sx in (-w * 0.42, w * 0.42):
            for sy in (-d * 0.42, d * 0.42):
                objs.append(add_tapered_leg("Leg", (sx, sy, 0.0), (sx, sy, 0.28), r_bot=0.016, r_top=0.024, mat=wood))
        objs.append(add_beveled_box("LoungerDeck", (0.0, -0.18, 0.30), (w, d * 0.66, 0.06), bevel=0.012, mat=wood))
        back = add_beveled_box("BackFrame", (0.0, 0.58, 0.54), (w, 0.66, 0.06), bevel=0.012, mat=wood)
        back.rotation_euler = (-0.65, 0.0, 0.0)
        objs.append(back)
        objs.append(add_cushion("Pad", (0.0, -0.18, 0.38), (w - 0.06, d * 0.64, 0.10), crown=0.020, mat=cush))
        target = (w, d, h)
    elif variant == "umbrella_table":
        objs.append(add_lathe("TableTop", [(0.61, 0.71), (0.62, 0.75), (0.60, 0.76)], segments=28, mat=wood))
        objs.append(add_lathe("UmbrellaPole", [(0.022, 0.0), (0.020, 2.38)], segments=12, mat=metal))
        objs.append(add_lathe("BaseWeight", [(0.26, 0.0), (0.24, 0.05)], segments=20, mat=metal))
        objs.append(add_lathe("Canopy", [(1.32, 1.98), (0.95, 2.18), (0.12, 2.40)], segments=16, cap_bottom=False, mat=shade, smooth=False))
        target = (2.64, 2.64, 2.40)
    elif variant == "bbq_grill":
        objs.append(add_beveled_box("Cart", (0.0, 0.0, 0.42), (0.72, 0.54, 0.76), bevel=0.014, mat=metal))
        for sign in (-1.0, 1.0):
            objs.append(add_beveled_box("SideShelf", (sign * 0.52, 0.0, 0.80), (0.30, 0.48, 0.03), bevel=0.008, mat=get_material("StainlessSteel")))
        objs.append(add_beveled_box("GrillHood", (0.0, 0.02, 0.96), (0.70, 0.52, 0.32), bevel=0.065, segments=3, mat=get_material("StainlessSteel")))
        objs.append(add_curved_tube("HoodHandle", [(-0.28, -0.28, 0.94), (0.28, -0.28, 0.94)], radius=0.012, mat=get_material("Chrome")))
        target = (1.3716, 0.6096, 1.1684)
    elif variant == "fire_pit":
        objs.append(add_lathe("StoneRing", [(0.48, 0.0), (0.50, 0.34), (0.34, 0.34), (0.32, 0.12)], segments=24, cap_top=False, mat=get_material("Terracotta")))
        objs.append(add_dome("Embers", (0.0, 0.0, 0.18), (0.24, 0.24, 0.10), u_segs=14, v_segs=7, mat=get_material("LightDiffuser")))
        target = (1.0668, 1.0668, 0.40)
    else:  # hot_tub
        objs.append(add_beveled_box("Skirt", (0.0, 0.0, 0.43), (2.10, 2.10, 0.86), bevel=0.065, segments=3, mat=get_material("AccentWood")))
        objs.append(add_stadium_shell("SpaBasin", 2.04, 2.04, 0.89, wall_t=0.14, floor_t=0.22, rim_lip=0.02, segments=28, corner_ratio=0.35, backrest_slope=0.0, mat=get_material("Porcelain")))
        objs.append(add_beveled_box("WaterPlane", (0.0, 0.0, 0.72), (1.72, 1.72, 0.02), bevel=0.01, mat=get_material("Glass")))
        target = (2.1336, 2.1336, 0.9144)
    finalize_and_export_glb(objs, out_path, target_size_m=target)


def gen_vehicle(out_path: Path, suv: bool = False) -> None:
    reset_scene()
    paint = get_material("CarPaint")
    glass = get_material("DarkGlass")
    rubber = get_material("TireRubber")
    chrome = get_material("Chrome")
    head = get_material("Headlight")
    w, d, h = (1.96, 4.82, 1.74) if suv else (1.84, 4.62, 1.44)
    cabin_len = d * (0.58 if suv else 0.46)
    cabin_y = 0.26 if suv else 0.18
    objs = [
        add_beveled_box("LowerBody", (0.0, 0.0, 0.48), (w, d, 0.58), bevel=0.12, segments=3, mat=paint),
        add_beveled_box("Greenhouse", (0.0, cabin_y, h * 0.68), (w * 0.82, cabin_len, h * 0.42), bevel=0.11, segments=3, mat=glass),
        add_beveled_box("RoofCap", (0.0, cabin_y + 0.06, h - 0.08), (w * 0.78, cabin_len * 0.86, 0.06), bevel=0.025, mat=paint),
    ]
    for sign in (-1.0, 1.0):
        objs.append(add_beveled_box(f"Headlight{sign}", (sign * w * 0.34, -d * 0.485, 0.54), (0.24, 0.06, 0.11), bevel=0.02, mat=head))
    # 4 sculpted wheels + chrome alloy centers
    wheel_r = 0.36 if suv else 0.33
    for sx in (-w * 0.46, w * 0.46):
        for sy in (-d * 0.31, d * 0.31):
            tire = add_lathe("Tire", [(wheel_r, -0.11), (wheel_r, 0.11)], segments=20, mat=rubber)
            tire.rotation_euler = (0.0, 1.5708, 0.0)
            tire.location = (sx, sy, wheel_r)
            objs.append(tire)
            rim = add_lathe("Rim", [(wheel_r * 0.58, -0.12), (wheel_r * 0.58, 0.12)], segments=14, mat=chrome)
            rim.rotation_euler = (0.0, 1.5708, 0.0)
            rim.location = (sx, sy, wheel_r)
            objs.append(rim)
    finalize_and_export_glb(objs, out_path, target_size_m=(w, d, h))


def gen_tree_or_shrub(out_path: Path, is_shrub: bool = False) -> None:
    reset_scene()
    leaf = get_material("Foliage")
    bark = get_material("AccentWood")
    objs = []
    if is_shrub:
        for cx, cy, cz, rx in ((0.0, 0.0, 0.42, 0.42), (-0.22, 0.16, 0.36, 0.32), (0.22, -0.14, 0.38, 0.33), (0.05, 0.24, 0.34, 0.28)):
            objs.append(add_dome("ShrubLobe", (cx, cy, cz), (rx, rx * 0.92, rx * 0.85), u_segs=14, v_segs=8, mat=leaf))
        target = (1.0668, 1.0668, 0.9144)
    else:
        objs.append(add_tapered_leg("Trunk", (0.0, 0.0, 0.0), (0.0, 0.0, 2.2), r_bot=0.22, r_top=0.12, segments=12, mat=bark))
        for cx, cy, cz, rx in ((0.0, 0.0, 3.25, 1.25), (-0.65, 0.35, 2.75, 0.92), (0.68, -0.30, 2.85, 0.95), (0.15, 0.65, 2.90, 0.88), (-0.25, -0.60, 2.80, 0.86)):
            objs.append(add_dome("Canopy", (cx, cy, cz), (rx, rx * 0.95, rx * 0.78), u_segs=16, v_segs=9, mat=leaf))
        target = (3.048, 3.048, 4.572)
    finalize_and_export_glb(objs, out_path, target_size_m=target)


def generate_all(assets_root: Path) -> list[str]:
    """Generate all sculpted lighting, decor, patio, vehicle & landscape `.glb` assets."""
    specs = [
        ("lighting", "table_lamp", lambda p: gen_lamp(p, False)),
        ("lighting", "floor_lamp", lambda p: gen_lamp(p, True)),
        ("lighting", "chandelier_linear", lambda p: gen_chandelier(p, "linear")),
        ("lighting", "chandelier_round", lambda p: gen_chandelier(p, "round")),
        ("lighting", "pendant_light", lambda p: gen_chandelier(p, "pendant")),
        ("lighting", "ceiling_flush_light", lambda p: gen_chandelier(p, "flush")),
        ("decor", "potted_plant_small", lambda p: gen_plant(p, "small")),
        ("decor", "potted_plant_tall", lambda p: gen_plant(p, "tall")),
        ("decor", "monstera_planter", lambda p: gen_plant(p, "monstera")),
        ("decor", "piano_upright", gen_piano_upright),
        ("decor", "wall_mirror_round", lambda p: gen_mirror_or_art(p, True)),
        ("decor", "wall_art_framed", lambda p: gen_mirror_or_art(p, False)),
        ("decor", "coat_rack", lambda p: gen_coat_rack_or_bench(p, True)),
        ("decor", "bench_entryway", lambda p: gen_coat_rack_or_bench(p, False)),
        ("outdoor", "patio_lounge_chair", lambda p: gen_patio(p, "lounge")),
        ("outdoor", "patio_table_umbrella", lambda p: gen_patio(p, "umbrella_table")),
        ("outdoor", "bbq_grill", lambda p: gen_patio(p, "bbq_grill")),
        ("outdoor", "fire_pit", lambda p: gen_patio(p, "fire_pit")),
        ("outdoor", "hot_tub", lambda p: gen_patio(p, "hot_tub")),
        ("outdoor", "car_sedan", lambda p: gen_vehicle(p, False)),
        ("outdoor", "car_suv", lambda p: gen_vehicle(p, True)),
        ("outdoor", "tree_deciduous", lambda p: gen_tree_or_shrub(p, False)),
        ("outdoor", "shrub_round", lambda p: gen_tree_or_shrub(p, True)),
    ]
    built: list[str] = []
    for folder, name, fn in specs:
        fn(assets_root / folder / f"{name}.glb")
        built.append(name)
    return built
