"""Sculpted, pillowed Blender 5.3 generators for living & dining furniture."""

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


def _add_tapered_legs_rect(objs: list, w: float, d: float, leg_h: float, mat, inset: float = 0.08) -> None:
    hx = max(0.05, w * 0.5 - inset)
    hy = max(0.05, d * 0.5 - inset)
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            objs.append(
                add_tapered_leg(
                    f"Leg{sx}{sy}",
                    (sx * (hx + 0.025), sy * (hy + 0.025), 0.0),
                    (sx * hx, sy * hy, leg_h),
                    r_bot=0.015,
                    r_top=0.026,
                    mat=mat,
                )
            )


def gen_sofa(out_path: Path, variant: str = "sofa") -> None:
    reset_scene()
    uph = get_material("Upholstery")
    cush = get_material("Cushion")
    wood = get_material("AccentWood")
    objs = []

    if variant == "armchair":
        w, d, h = 0.8636, 0.8636, 0.8636
        _add_tapered_legs_rect(objs, w, d, 0.16, wood, inset=0.09)
        objs.append(add_beveled_box("Deck", (0.0, 0.02, 0.24), (w - 0.06, d - 0.06, 0.14), bevel=0.032, mat=uph))
        for sx in (-w * 0.5 + 0.08, w * 0.5 - 0.08):
            objs.append(add_beveled_box(f"Arm{sx}", (sx, -0.01, 0.44), (0.14, d - 0.06, 0.38), bevel=0.042, mat=uph))
        objs.append(add_beveled_box("BackShell", (0.0, d * 0.5 - 0.10, 0.54), (w - 0.04, 0.16, 0.52), bevel=0.042, mat=uph))
        objs.append(add_cushion("SeatCushion", (0.0, -0.05, 0.38), (w - 0.32, d - 0.26, 0.15), crown=0.032, mat=cush))
        objs.append(add_cushion("BackPillow", (0.0, 0.20, 0.62), (w - 0.34, 0.18, 0.36), crown=0.035, tilt_x_deg=-10.0, mat=cush))
        target = (w, d, h)
    elif variant in ("sofa", "loveseat", "sleeper"):
        w = 1.524 if variant == "loveseat" else 2.1336
        d, h = (0.9652, 0.8636) if variant == "sleeper" else (0.9144, 0.8636)
        cols = 2 if variant == "loveseat" else 3
        _add_tapered_legs_rect(objs, w, d, 0.15, wood, inset=0.10)
        objs.append(add_beveled_box("BaseDeck", (0.0, 0.02, 0.23), (w - 0.06, d - 0.05, 0.14), bevel=0.032, mat=uph))
        for sx in (-w * 0.5 + 0.09, w * 0.5 - 0.09):
            objs.append(add_beveled_box(f"Arm{sx}", (sx, -0.01, 0.44), (0.16, d - 0.05, 0.38), bevel=0.048, mat=uph))
        objs.append(add_beveled_box("BackFrame", (0.0, d * 0.5 - 0.10, 0.54), (w - 0.04, 0.16, 0.54), bevel=0.045, mat=uph))
        inner_w = w - 0.34
        cw = inner_w / cols
        for c in range(cols):
            cx = -inner_w * 0.5 + (c + 0.5) * cw
            objs.append(add_cushion(f"Seat{c}", (cx, -0.06, 0.38), (cw - 0.015, d - 0.24, 0.15), crown=0.032, mat=cush))
            objs.append(add_cushion(f"Back{c}", (cx, 0.22, 0.62), (cw - 0.02, 0.18, 0.36), crown=0.036, tilt_x_deg=-10.0, mat=cush))
        target = (w, d, h)
    elif variant in ("sectional_l", "sectional_u"):
        w, d, h = (3.10, 2.1336, 0.8636) if variant == "sectional_u" else (2.6416, 2.1336, 0.8636)
        # Main sofa wing along back (+Y)
        main_d = 0.92
        objs.append(add_beveled_box("MainBase", (0.0, d * 0.5 - main_d * 0.5, 0.22), (w - 0.04, main_d, 0.16), bevel=0.032, mat=uph))
        objs.append(add_beveled_box("MainBack", (0.0, d * 0.5 - 0.10, 0.54), (w - 0.04, 0.16, 0.54), bevel=0.044, mat=uph))
        # Right chaise wing (+X, forward toward -Y)
        chaise_w = 0.96
        objs.append(add_beveled_box("ChaiseBase", (w * 0.5 - chaise_w * 0.5, -0.04, 0.22), (chaise_w, d - 0.04, 0.16), bevel=0.032, mat=uph))
        objs.append(add_beveled_box("RightArm", (w * 0.5 - 0.09, 0.25, 0.44), (0.16, d * 0.65, 0.38), bevel=0.045, mat=uph))
        if variant == "sectional_u":
            objs.append(add_beveled_box("LeftWingBase", (-w * 0.5 + chaise_w * 0.5, -0.04, 0.22), (chaise_w, d - 0.04, 0.16), bevel=0.032, mat=uph))
            objs.append(add_beveled_box("LeftArm", (-w * 0.5 + 0.09, 0.25, 0.44), (0.16, d * 0.65, 0.38), bevel=0.045, mat=uph))
            objs.append(add_cushion("LeftChaisePad", (-w * 0.5 + chaise_w * 0.5 + 0.05, -0.22, 0.38), (chaise_w - 0.20, d - main_d - 0.08, 0.15), crown=0.030, mat=cush))
        else:
            objs.append(add_beveled_box("LeftArm", (-w * 0.5 + 0.09, d * 0.5 - main_d * 0.5, 0.44), (0.16, main_d, 0.38), bevel=0.045, mat=uph))
        cols = 4 if variant == "sectional_u" else 3
        inner_w = w - 0.32
        cw = inner_w / cols
        for c in range(cols):
            cx = -inner_w * 0.5 + (c + 0.5) * cw
            objs.append(add_cushion(f"MainSeat{c}", (cx, d * 0.5 - main_d * 0.5 - 0.04, 0.38), (cw - 0.02, main_d - 0.24, 0.15), crown=0.030, mat=cush))
            objs.append(add_cushion(f"MainBack{c}", (cx, d * 0.5 - 0.24, 0.62), (cw - 0.02, 0.17, 0.35), crown=0.035, tilt_x_deg=-10.0, mat=cush))
        objs.append(add_cushion("RightChaisePad", (w * 0.5 - chaise_w * 0.5 - 0.05, -0.22, 0.38), (chaise_w - 0.20, d - main_d - 0.08, 0.15), crown=0.030, mat=cush))
        _add_tapered_legs_rect(objs, w, d, 0.14, wood, inset=0.12)
        target = (w, d, h)
    else:  # chaise_lounge
        w, d, h = 0.84, 1.68, 0.84
        _add_tapered_legs_rect(objs, w, d, 0.15, wood, inset=0.09)
        objs.append(add_beveled_box("Frame", (0.0, 0.0, 0.24), (w - 0.04, d - 0.04, 0.14), bevel=0.035, mat=uph))
        objs.append(add_beveled_box("BackSlope", (0.0, d * 0.5 - 0.18, 0.54), (w - 0.04, 0.22, 0.54), bevel=0.048, mat=uph))
        objs[-1].rotation_euler = (-0.28, 0.0, 0.0)
        objs.append(add_cushion("LoungePad", (0.0, -0.06, 0.38), (w - 0.08, d - 0.24, 0.15), crown=0.032, mat=cush))
        objs.append(add_cushion("HeadPillow", (0.0, 0.52, 0.62), (w - 0.18, 0.18, 0.26), crown=0.032, tilt_x_deg=-15.0, mat=cush))
        target = (w, d, h)

    finalize_and_export_glb(objs, out_path, target_size_m=target)


def gen_ottoman_or_stool(out_path: Path, variant: str = "ottoman") -> None:
    reset_scene()
    cush = get_material("Cushion")
    wood = get_material("AccentWood")
    chrome = get_material("Chrome")
    objs = []
    if variant == "ottoman":
        w, d, h = 0.76, 0.61, 0.43
        _add_tapered_legs_rect(objs, w, d, 0.14, wood, inset=0.08)
        objs.append(add_cushion("PoufTop", (0.0, 0.0, 0.28), (w, d, 0.24), crown=0.035, mat=cush))
        target = (w, d, h)
    elif variant == "accent_stool":
        objs.append(add_lathe("Pouf", [(0.19, 0.0), (0.23, 0.14), (0.23, 0.34), (0.19, 0.44), (0.08, 0.46)], segments=24, mat=cush))
        target = (0.46, 0.46, 0.46)
    else:
        # bar_stool or counter_stool
        h = 0.76 if variant == "bar_stool" else 0.64
        objs.append(add_lathe("BaseDisc", [(0.20, 0.0), (0.18, 0.025), (0.04, 0.04)], segments=20, mat=chrome))
        objs.append(add_lathe("Stem", [(0.026, 0.03), (0.024, h - 0.12)], segments=14, mat=chrome))
        objs.append(add_lathe("FootRing", [(0.16, h * 0.32), (0.17, h * 0.34), (0.15, h * 0.34)], segments=20, cap_top=False, cap_bottom=False, mat=chrome))
        objs.append(add_cushion("Seat", (0.0, -0.01, h - 0.07), (0.40, 0.38, 0.11), crown=0.025, mat=get_material("Leather")))
        objs.append(add_cushion("LowBack", (0.0, 0.17, h + 0.09), (0.38, 0.07, 0.20), crown=0.018, mat=get_material("Leather")))
        target = (0.42, 0.42, h + 0.18)
    finalize_and_export_glb(objs, out_path, target_size_m=target)


def gen_dining_or_office_chair(out_path: Path, variant: str = "dining") -> None:
    reset_scene()
    wood = get_material("PrimaryWood")
    cush = get_material("Cushion")
    uph = get_material("Upholstery")
    chrome = get_material("Chrome")
    matte = get_material("MatteBlack")
    objs = []

    if variant == "dining":
        w, d, h = 0.4826, 0.508, 0.889
        _add_tapered_legs_rect(objs, w, d, 0.43, wood, inset=0.045)
        objs.append(add_cushion("SeatPad", (0.0, -0.01, 0.46), (w - 0.04, d - 0.05, 0.065), crown=0.016, mat=cush))
        # Curved backrest posts & contoured rail
        for sx in (-w * 0.40, w * 0.40):
            objs.append(add_curved_tube(f"BackPost{sx}", [(sx, d * 0.40, 0.44), (sx, d * 0.44, 0.68), (sx, d * 0.48, h)], radius=0.016, mat=wood))
        objs.append(add_cushion("BackRest", (0.0, d * 0.44, h - 0.14), (w - 0.08, 0.055, 0.24), crown=0.015, tilt_x_deg=-8.0, mat=cush))
        target = (w, d, h)
    else:  # office_chair or gaming_chair
        is_gaming = variant == "gaming"
        w, d, h = (0.66, 0.66, 1.24) if is_gaming else (0.6096, 0.6096, 0.9652)
        seat_mat = get_material("Leather") if is_gaming else uph
        # 5-star caster base
        for i in range(5):
            ang = i * (2.0 * 3.14159265 / 5.0)
            import math
            rx, ry = 0.28 * math.cos(ang), 0.28 * math.sin(ang)
            objs.append(add_curved_tube(f"StarArm{i}", [(0.0, 0.0, 0.10), (rx * 0.6, ry * 0.6, 0.08), (rx, ry, 0.04)], radius=0.016, mat=chrome))
            objs.append(add_lathe(f"Wheel{i}", [(0.025, 0.0), (0.025, 0.03)], segments=10, center=(rx, ry, 0.0), mat=matte))
        objs.append(add_lathe("Cylinder", [(0.028, 0.08), (0.024, 0.43)], segments=12, mat=matte))
        objs.append(add_cushion("Seat", (0.0, -0.02, 0.46), (w * 0.78, d * 0.76, 0.10), crown=0.022, mat=seat_mat))
        back_h = h - 0.48
        objs.append(add_cushion("Back", (0.0, d * 0.28, 0.48 + back_h * 0.52), (w * 0.72, 0.10, back_h), crown=0.025, tilt_x_deg=-9.0, mat=seat_mat))
        for sx in (-w * 0.40, w * 0.40):
            objs.append(add_curved_tube(f"Arm{sx}", [(sx * 0.85, 0.02, 0.46), (sx, 0.02, 0.64), (sx, -0.14, 0.64)], radius=0.016, mat=matte))
        target = (w, d, h)
    finalize_and_export_glb(objs, out_path, target_size_m=target)


def gen_dining_bench(out_path: Path) -> None:
    reset_scene()
    wood = get_material("PrimaryWood")
    cush = get_material("Cushion")
    objs = []
    _add_tapered_legs_rect(objs, 1.36, 0.40, 0.40, wood, inset=0.07)
    objs.append(add_beveled_box("BenchRail", (0.0, 0.0, 0.39), (1.36, 0.38, 0.04), bevel=0.010, mat=wood))
    objs.append(add_cushion("BenchCushion", (0.0, 0.0, 0.43), (1.34, 0.38, 0.07), crown=0.016, mat=cush))
    finalize_and_export_glb(objs, out_path, target_size_m=(1.3716, 0.4064, 0.4572))


def gen_table(out_path: Path, variant: str = "dining") -> None:
    reset_scene()
    wood = get_material("PrimaryWood")
    accent = get_material("AccentWood")
    objs = []
    if variant == "dining_round":
        w = d = 1.2192
        h = 0.762
        objs.append(add_lathe("RoundTop", [(0.60, h - 0.042), (0.61, h - 0.02), (0.60, h)], segments=32, mat=wood))
        objs.append(add_lathe("Pedestal", [(0.30, 0.0), (0.28, 0.045), (0.11, 0.14), (0.09, h * 0.55), (0.16, h - 0.04)], segments=24, mat=accent))
        target = (w, d, h)
    elif variant == "coffee":
        w, d, h = 1.2192, 0.6096, 0.4572
        _add_tapered_legs_rect(objs, w, d, h - 0.04, accent, inset=0.07)
        objs.append(add_beveled_box("Top", (0.0, 0.0, h - 0.022), (w, d, 0.044), bevel=0.014, segments=3, mat=wood))
        objs.append(add_beveled_box("LowerShelf", (0.0, 0.0, 0.15), (w - 0.18, d - 0.14, 0.024), bevel=0.006, mat=wood))
        target = (w, d, h)
    elif variant == "end":
        w, d, h = 0.5588, 0.5588, 0.6096
        _add_tapered_legs_rect(objs, w, d, h - 0.036, accent, inset=0.05)
        objs.append(add_beveled_box("Top", (0.0, 0.0, h - 0.018), (w, d, 0.036), bevel=0.012, segments=3, mat=wood))
        target = (w, d, h)
    else:
        w, d, h = 1.8288, 0.9144, 0.762
        _add_tapered_legs_rect(objs, w, d, h - 0.045, accent, inset=0.09)
        objs.append(add_beveled_box("Apron", (0.0, 0.0, h - 0.07), (w - 0.22, d - 0.22, 0.06), bevel=0.008, mat=accent))
        objs.append(add_beveled_box("TableTop", (0.0, 0.0, h - 0.022), (w, d, 0.044), bevel=0.014, segments=3, mat=wood))
        target = (w, d, h)
    finalize_and_export_glb(objs, out_path, target_size_m=target)


def generate_all(assets_root: Path) -> list[str]:
    """Generate all 19 sculpted living/dining seating & table `.glb` assets."""
    out_dir = assets_root / "furniture"
    specs = [
        ("sofa", lambda p: gen_sofa(p, "sofa")),
        ("loveseat", lambda p: gen_sofa(p, "loveseat")),
        ("armchair", lambda p: gen_sofa(p, "armchair")),
        ("sectional_sofa_l", lambda p: gen_sofa(p, "sectional_l")),
        ("sectional_sofa_u", lambda p: gen_sofa(p, "sectional_u")),
        ("sofa_sleeper", lambda p: gen_sofa(p, "sleeper")),
        ("chaise_lounge", lambda p: gen_sofa(p, "chaise")),
        ("ottoman", lambda p: gen_ottoman_or_stool(p, "ottoman")),
        ("accent_stool", lambda p: gen_ottoman_or_stool(p, "accent_stool")),
        ("bar_stool", lambda p: gen_ottoman_or_stool(p, "bar_stool")),
        ("counter_stool", lambda p: gen_ottoman_or_stool(p, "counter_stool")),
        ("dining_chair", lambda p: gen_dining_or_office_chair(p, "dining")),
        ("office_chair", lambda p: gen_dining_or_office_chair(p, "office")),
        ("gaming_chair", lambda p: gen_dining_or_office_chair(p, "gaming")),
        ("dining_bench", gen_dining_bench),
        ("dining_table", lambda p: gen_table(p, "dining")),
        ("dining_table_round", lambda p: gen_table(p, "dining_round")),
        ("coffee_table", lambda p: gen_table(p, "coffee")),
        ("end_table", lambda p: gen_table(p, "end")),
    ]
    built: list[str] = []
    for name, fn in specs:
        fn(out_dir / f"{name}.glb")
        built.append(name)
    return built
