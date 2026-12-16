"""Sculpted Blender 5.3 generators for beds, bedroom casework, desks, and storage."""

from __future__ import annotations

from pathlib import Path

from common_materials import get_material
from common_mesh import (
    add_beveled_box,
    add_cushion,
    add_curved_tube,
    add_lathe,
    add_tapered_leg,
    finalize_and_export_glb,
    reset_scene,
)


def _add_bed_common(
    objs: list,
    w: float,
    d: float,
    head_h: float,
    *,
    two_pillows: bool = True,
    wood_mat=None,
) -> None:
    wood = wood_mat or get_material("PrimaryWood")
    bedding = get_material("Bedding")
    pillow = get_material("Pillow")
    uph = get_material("Upholstery")
    # Turned legs
    for sx in (-w * 0.45, w * 0.45):
        for sy in (-d * 0.46, d * 0.46):
            objs.append(add_tapered_leg("Leg", (sx, sy, 0.0), (sx, sy, 0.16), r_bot=0.018, r_top=0.030, mat=wood))
    # Chamfered platform rail & upholstered headboard
    objs.append(add_beveled_box("PlatformFrame", (0.0, 0.0, 0.22), (w, d, 0.16), bevel=0.018, mat=wood))
    objs.append(add_beveled_box("HeadboardFrame", (0.0, d * 0.5 - 0.045, head_h * 0.5), (w, 0.08, head_h), bevel=0.020, mat=wood))
    objs.append(add_cushion("HeadboardInsert", (0.0, d * 0.5 - 0.09, head_h * 0.56), (w - 0.14, 0.06, head_h * 0.62), crown=0.022, mat=uph))
    # Mattress & folded duvet quilt
    objs.append(add_cushion("Mattress", (0.0, -0.02, 0.39), (w - 0.06, d - 0.12, 0.22), crown=0.024, mat=bedding))
    objs.append(add_cushion("Duvet", (0.0, -0.18, 0.43), (w + 0.02, d * 0.64, 0.20), crown=0.030, mat=bedding))
    # Pillows
    if two_pillows:
        pw = (w - 0.28) * 0.48
        for px in (-w * 0.24, w * 0.24):
            objs.append(add_cushion("Pillow", (px, d * 0.5 - 0.32, 0.54), (pw, 0.38, 0.12), crown=0.032, tilt_x_deg=-12.0, mat=pillow))
    else:
        objs.append(add_cushion("Pillow", (0.0, d * 0.5 - 0.30, 0.53), (w * 0.68, 0.36, 0.11), crown=0.030, tilt_x_deg=-12.0, mat=pillow))


def gen_bed(out_path: Path, variant: str = "queen") -> None:
    reset_scene()
    objs: list = []
    if variant == "king":
        w, d, h = 1.9304, 2.032, 1.08
        _add_bed_common(objs, w, d, h, two_pillows=True)
    elif variant == "cal_king":
        w, d, h = 1.8288, 2.1336, 1.08
        _add_bed_common(objs, w, d, h, two_pillows=True)
    elif variant == "full":
        w, d, h = 1.3716, 1.905, 1.02
        _add_bed_common(objs, w, d, h, two_pillows=True)
    elif variant == "twin":
        w, d, h = 0.9906, 1.905, 0.96
        _add_bed_common(objs, w, d, h, two_pillows=False)
    elif variant == "bunk":
        w, d, h = 1.0414, 2.0066, 1.68
        wood = get_material("PrimaryWood")
        bedding = get_material("Bedding")
        pillow = get_material("Pillow")
        for sx in (-w * 0.46, w * 0.46):
            for sy in (-d * 0.47, d * 0.47):
                objs.append(add_beveled_box("CornerPost", (sx, sy, h * 0.5), (0.06, 0.06, h), bevel=0.008, mat=wood))
        for bz in (0.30, 1.16):
            objs.append(add_beveled_box("BunkRail", (0.0, 0.0, bz), (w - 0.04, d - 0.04, 0.12), bevel=0.010, mat=wood))
            objs.append(add_cushion("BunkMattress", (0.0, 0.0, bz + 0.12), (w - 0.12, d - 0.14, 0.16), crown=0.02, mat=bedding))
            objs.append(add_cushion("BunkPillow", (0.0, d * 0.34, bz + 0.24), (0.58, 0.32, 0.10), crown=0.024, tilt_x_deg=-10.0, mat=pillow))
        # Upper safety guardrail + ladder
        objs.append(add_beveled_box("TopGuardRail", (-w * 0.46, 0.0, 1.46), (0.04, d - 0.10, 0.08), bevel=0.006, mat=wood))
        for lx in (-w * 0.48,):
            for ly in (-0.42, -0.08):
                objs.append(add_curved_tube("LadderRail", [(lx, ly, 0.0), (lx, ly, 1.42)], radius=0.015, mat=wood))
            for rz in (0.30, 0.58, 0.86, 1.14):
                objs.append(add_curved_tube("Rung", [(lx, -0.42, rz), (lx, -0.08, rz)], radius=0.012, mat=wood))
    else:  # queen
        w, d, h = 1.524, 2.032, 1.06
        _add_bed_common(objs, w, d, h, two_pillows=True)
    finalize_and_export_glb(objs, out_path, target_size_m=(w, d, h))


def gen_baby_crib(out_path: Path) -> None:
    reset_scene()
    wood = get_material("Body", hex_override="#F5F3EE")
    accent = get_material("PrimaryWood")
    bedding = get_material("Bedding")
    w, d, h = 1.3716, 0.762, 0.9652
    objs = []
    for sx in (-w * 0.47, w * 0.47):
        for sy in (-d * 0.46, d * 0.46):
            objs.append(add_tapered_leg("Leg", (sx, sy, 0.0), (sx, sy, 0.24), r_bot=0.016, r_top=0.025, mat=accent))
            objs.append(add_beveled_box("Post", (sx, sy, 0.58), (0.045, 0.045, 0.74), bevel=0.008, mat=wood))
    objs.append(add_beveled_box("Deck", (0.0, 0.0, 0.28), (w - 0.04, d - 0.04, 0.06), bevel=0.010, mat=wood))
    objs.append(add_cushion("CribMattress", (0.0, 0.0, 0.37), (w - 0.10, d - 0.10, 0.14), crown=0.018, mat=bedding))
    for sy in (-d * 0.46, d * 0.46):
        objs.append(add_beveled_box("TopRail", (0.0, sy, h - 0.03), (w - 0.04, 0.04, 0.05), bevel=0.010, mat=wood))
        for i in range(9):
            bx = -w * 0.40 + i * (w * 0.80 / 8.0)
            objs.append(add_curved_tube("Slat", [(bx, sy, 0.30), (bx, sy, h - 0.04)], radius=0.009, mat=wood))
    finalize_and_export_glb(objs, out_path, target_size_m=(w, d, h))


def gen_casework(out_path: Path, variant: str = "dresser") -> None:
    reset_scene()
    wood = get_material("PrimaryWood")
    accent = get_material("AccentWood")
    brass = get_material("BrassHardware")
    objs = []

    if variant == "nightstand":
        w, d, h = 0.5588, 0.4572, 0.6096
        rows = 2
    elif variant == "armoire":
        w, d, h = 1.0668, 0.5588, 1.9812
        rows = 0
    elif variant == "makeup_vanity":
        w, d, h = 1.1176, 0.4826, 1.3208
        rows = 2
    else:  # dresser
        w, d, h = 1.524, 0.4826, 0.8636
        rows = 3

    for sx in (-w * 0.44, w * 0.44):
        for sy in (-d * 0.42, d * 0.42):
            objs.append(add_tapered_leg("Leg", (sx, sy, 0.0), (sx, sy, 0.14), r_bot=0.014, r_top=0.024, mat=accent))

    if variant == "armoire":
        objs.append(add_beveled_box("ArmoireBox", (0.0, 0.0, 0.14 + (h - 0.18) * 0.5), (w, d, h - 0.18), bevel=0.016, mat=wood))
        objs.append(add_beveled_box("CrownTop", (0.0, -0.01, h - 0.025), (w + 0.04, d + 0.03, 0.05), bevel=0.012, mat=accent))
        for sign in (-1.0, 1.0):
            objs.append(add_beveled_box(f"Door{sign}", (sign * w * 0.24, -d * 0.5 - 0.008, 0.14 + (h - 0.18) * 0.5), (w * 0.46, 0.024, h - 0.24), bevel=0.010, mat=wood))
            objs.append(add_curved_tube(f"Pull{sign}", [(sign * 0.05, -d * 0.5 - 0.034, h * 0.46), (sign * 0.05, -d * 0.5 - 0.034, h * 0.58)], radius=0.009, mat=brass))
    elif variant == "makeup_vanity":
        table_h = 0.76
        objs.append(add_beveled_box("ApronBody", (0.0, 0.0, table_h - 0.10), (w, d, 0.18), bevel=0.014, mat=wood))
        for sign in (-1.0, 1.0):
            for sy in (-d * 0.42, d * 0.42):
                objs.append(add_tapered_leg("Leg", (sign * w * 0.44, sy, 0.0), (sign * w * 0.44, sy, table_h - 0.18), r_bot=0.014, r_top=0.024, mat=accent))
            objs.append(add_beveled_box(f"Drawer{sign}", (sign * w * 0.24, -d * 0.5 - 0.008, table_h - 0.10), (w * 0.44, 0.020, 0.13), bevel=0.008, mat=wood))
            objs.append(add_lathe(f"Knob{sign}", [(0.014, 0.0), (0.016, 0.020)], segments=12, center=(sign * w * 0.24, -d * 0.5 - 0.018, table_h - 0.10), mat=brass))
            objs[-1].rotation_euler = (1.5708, 0.0, 0.0)
        # Round framed vanity mirror above deck
        mirror = add_lathe("MirrorFrame", [(0.26, 0.0), (0.28, 0.025)], segments=28, mat=accent)
        mirror.rotation_euler = (1.5708, 0.0, 0.0)
        mirror.location = (0.0, d * 0.36, 1.04)
        objs.append(mirror)
        glass = add_lathe("MirrorGlass", [(0.24, 0.0), (0.24, 0.015)], segments=28, mat=get_material("Glass"))
        glass.rotation_euler = (1.5708, 0.0, 0.0)
        glass.location = (0.0, d * 0.34, 1.04)
        objs.append(glass)
    else:
        body_h = h - 0.14
        objs.append(add_beveled_box("Case", (0.0, 0.0, 0.14 + body_h * 0.5), (w, d, body_h), bevel=0.016, mat=wood))
        objs.append(add_beveled_box("TopCap", (0.0, -0.005, h - 0.016), (w + 0.02, d + 0.02, 0.032), bevel=0.010, mat=accent))
        cols = 2 if w > 0.90 else 1
        dw = (w - 0.06) / cols
        dh = (body_h - 0.06) / rows
        for r in range(rows):
            dz = 0.16 + (r + 0.5) * dh
            for c in range(cols):
                dx = -(w - 0.06) * 0.5 + (c + 0.5) * dw
                objs.append(add_beveled_box(f"Drawer{r}{c}", (dx, -d * 0.5 - 0.008, dz), (dw - 0.014, 0.020, dh - 0.016), bevel=0.006, mat=wood))
                objs.append(add_curved_tube(f"Pull{r}{c}", [(dx - dw * 0.16, -d * 0.5 - 0.026, dz), (dx + dw * 0.16, -d * 0.5 - 0.026, dz)], radius=0.008, mat=brass))
    finalize_and_export_glb(objs, out_path, target_size_m=(w, d, h))


def gen_desk_or_storage(out_path: Path, variant: str = "desk") -> None:
    reset_scene()
    wood = get_material("PrimaryWood")
    accent = get_material("AccentWood")
    brass = get_material("BrassHardware")
    uph = get_material("Upholstery")
    objs = []

    if variant == "bookshelf":
        w, d, h = 0.9144, 0.3556, 1.8288
        for sx in (-w * 0.5 + 0.018, w * 0.5 - 0.018):
            objs.append(add_beveled_box("Side", (sx, 0.0, h * 0.5), (0.036, d, h), bevel=0.008, mat=wood))
        objs.append(add_beveled_box("Back", (0.0, d * 0.5 - 0.01, h * 0.5), (w - 0.02, 0.02, h - 0.02), bevel=0.004, mat=accent))
        for i in range(6):
            sz = 0.06 + i * ((h - 0.09) / 5.0)
            objs.append(add_beveled_box(f"Shelf{i}", (0.0, 0.0, sz), (w - 0.04, d - 0.02, 0.030), bevel=0.006, mat=wood))
            if i < 4:
                bx = -w * 0.15 if i % 2 == 0 else w * 0.14
                objs.append(add_beveled_box(f"Books{i}", (bx, -0.02, sz + 0.13), (w * 0.36, d * 0.60, 0.22), bevel=0.010, mat=uph))
        target = (w, d, h)
    elif variant == "tv_console":
        w, d, h = 1.524, 0.4572, 0.6096
        for sx in (-w * 0.44, w * 0.44):
            for sy in (-d * 0.40, d * 0.40):
                objs.append(add_tapered_leg("Leg", (sx, sy, 0.0), (sx, sy, 0.15), r_bot=0.014, r_top=0.024, mat=accent))
        objs.append(add_beveled_box("CredenzaBox", (0.0, 0.0, 0.15 + (h - 0.15) * 0.5), (w, d, h - 0.15), bevel=0.016, mat=wood))
        for sign in (-1.0, 1.0):
            objs.append(add_beveled_box(f"Door{sign}", (sign * w * 0.33, -d * 0.5 - 0.008, 0.38), (w * 0.28, 0.020, h - 0.22), bevel=0.008, mat=wood))
        objs.append(add_beveled_box("MediaBay", (0.0, -d * 0.5 + 0.02, 0.38), (w * 0.30, 0.06, h - 0.26), bevel=0.006, mat=get_material("MatteBlack")))
        target = (w, d, h)
    else:  # desk
        w, d, h = 1.524, 0.762, 0.762
        objs.append(add_beveled_box("DeskTop", (0.0, 0.0, h - 0.020), (w, d, 0.040), bevel=0.012, mat=wood))
        for sy in (-d * 0.42, d * 0.42):
            objs.append(add_tapered_leg("LeftLeg", (-w * 0.45, sy, 0.0), (-w * 0.45, sy, h - 0.03), r_bot=0.016, r_top=0.028, mat=accent))
        ped_w = 0.40
        objs.append(add_beveled_box("Pedestal", (w * 0.5 - ped_w * 0.5 - 0.02, 0.0, (h - 0.04) * 0.5), (ped_w, d - 0.06, h - 0.04), bevel=0.012, mat=wood))
        for r in range(3):
            dz = 0.14 + r * ((h - 0.20) / 3.0)
            objs.append(add_curved_tube(f"Pull{r}", [(w * 0.5 - ped_w * 0.5 - 0.10, -d * 0.5 + 0.01, dz), (w * 0.5 - ped_w * 0.5 + 0.06, -d * 0.5 + 0.01, dz)], radius=0.008, mat=brass))
        target = (w, d, h)
    finalize_and_export_glb(objs, out_path, target_size_m=target)


def generate_all(assets_root: Path) -> list[str]:
    """Generate all 14 sculpted bedroom & study furniture `.glb` assets."""
    out_dir = assets_root / "furniture"
    specs = [
        ("bed_king", lambda p: gen_bed(p, "king")),
        ("bed_queen", lambda p: gen_bed(p, "queen")),
        ("bed_twin", lambda p: gen_bed(p, "twin")),
        ("bed_full", lambda p: gen_bed(p, "full")),
        ("bed_california_king", lambda p: gen_bed(p, "cal_king")),
        ("bed_bunk", lambda p: gen_bed(p, "bunk")),
        ("baby_crib", gen_baby_crib),
        ("nightstand", lambda p: gen_casework(p, "nightstand")),
        ("dresser", lambda p: gen_casework(p, "dresser")),
        ("wardrobe_armoire", lambda p: gen_casework(p, "armoire")),
        ("vanity_makeup_table", lambda p: gen_casework(p, "makeup_vanity")),
        ("desk", lambda p: gen_desk_or_storage(p, "desk")),
        ("bookshelf", lambda p: gen_desk_or_storage(p, "bookshelf")),
        ("tv_console", lambda p: gen_desk_or_storage(p, "tv_console")),
    ]
    built: list[str] = []
    for name, fn in specs:
        fn(out_dir / f"{name}.glb")
        built.append(name)
    return built
