"""Sculpted Blender 5.3 generators for plumbing & bath fixtures."""

from __future__ import annotations

from pathlib import Path

from common_materials import get_material
from common_mesh import (
    add_beveled_box,
    add_curved_tube,
    add_dome,
    add_lathe,
    add_stadium_shell,
    finalize_and_export_glb,
    reset_scene,
)


def _add_gooseneck_faucet(objs: list, bx: float, by: float, bz: float, mat) -> None:
    objs.append(
        add_lathe(
            "FaucetBase",
            [(0.022, 0.0), (0.020, 0.014), (0.014, 0.032)],
            segments=14,
            center=(bx, by, bz),
            mat=mat,
        )
    )
    objs.append(
        add_curved_tube(
            "FaucetNeck",
            [
                (bx, by, bz + 0.028),
                (bx, by, bz + 0.165),
                (bx, by - 0.045, bz + 0.215),
                (bx, by - 0.105, bz + 0.175),
                (bx, by - 0.115, bz + 0.130),
            ],
            radius=0.009,
            bevel_res=4,
            res_u=10,
            mat=mat,
        )
    )
    objs.append(
        add_lathe(
            "FaucetHandle",
            [(0.010, 0.0), (0.012, 0.010), (0.007, 0.045)],
            segments=10,
            center=(bx + 0.045, by, bz),
            mat=mat,
        )
    )


def gen_toilet(out_path: Path, wall_hung: bool = False) -> None:
    reset_scene()
    porc = get_material("Porcelain")
    chrome = get_material("Chrome")
    objs = []

    if not wall_hung:
        # Smooth sculpted floor pedestal + swept oval bowl
        objs.append(
            add_lathe(
                "Pedestal",
                [
                    (0.14, 0.0),
                    (0.13, 0.06),
                    (0.10, 0.18),
                    (0.16, 0.29),
                    (0.19, 0.38),
                ],
                segments=24,
                center=(0.0, -0.09, 0.0),
                rx_scale=0.95,
                ry_scale=1.22,
                mat=porc,
            )
        )
        # Inner bowl basin rim & gently domed seat lid
        objs.append(
            add_lathe(
                "SeatLid",
                [
                    (0.185, 0.38),
                    (0.195, 0.398),
                    (0.170, 0.422),
                    (0.080, 0.435),
                ],
                segments=24,
                center=(0.0, -0.09, 0.0),
                rx_scale=0.96,
                ry_scale=1.20,
                mat=porc,
            )
        )
        # Chamfered curved porcelain tank against +Y wall
        objs.append(
            add_beveled_box(
                "Tank",
                (0.0, 0.23, 0.54),
                (0.42, 0.19, 0.36),
                bevel=0.032,
                segments=3,
                mat=porc,
            )
        )
        objs.append(
            add_beveled_box(
                "TankLid",
                (0.0, 0.23, 0.725),
                (0.44, 0.21, 0.032),
                bevel=0.012,
                segments=2,
                mat=porc,
            )
        )
        objs.append(
            add_beveled_box(
                "FlushLever",
                (-0.18, 0.13, 0.65),
                (0.045, 0.022, 0.018),
                bevel=0.005,
                mat=chrome,
            )
        )
        target = (0.4572, 0.7112, 0.7366)
    else:
        objs.append(
            add_lathe(
                "SuspendedBowl",
                [
                    (0.09, 0.14),
                    (0.14, 0.24),
                    (0.18, 0.38),
                    (0.19, 0.42),
                ],
                segments=24,
                center=(0.0, -0.02, 0.0),
                rx_scale=0.95,
                ry_scale=1.25,
                mat=porc,
            )
        )
        objs.append(
            add_lathe(
                "SeatLid",
                [(0.18, 0.42), (0.185, 0.445), (0.08, 0.46)],
                segments=24,
                center=(0.0, -0.02, 0.0),
                rx_scale=0.95,
                ry_scale=1.22,
                mat=porc,
            )
        )
        objs.append(
            add_beveled_box(
                "WallCollar",
                (0.0, 0.23, 0.33),
                (0.32, 0.06, 0.26),
                bevel=0.015,
                mat=porc,
            )
        )
        target = (0.38, 0.56, 0.46)

    finalize_and_export_glb(objs, out_path, target_size_m=target)


def gen_bidet(out_path: Path) -> None:
    reset_scene()
    porc = get_material("Porcelain")
    chrome = get_material("Chrome")
    objs = [
        add_lathe(
            "BidetBody",
            [(0.13, 0.0), (0.12, 0.08), (0.16, 0.26), (0.185, 0.38), (0.19, 0.41)],
            segments=24,
            rx_scale=0.94,
            ry_scale=1.28,
            mat=porc,
        ),
        add_lathe(
            "Faucet",
            [(0.02, 0.41), (0.015, 0.47), (0.012, 0.50)],
            segments=12,
            center=(0.0, 0.16, 0.0),
            mat=chrome,
        ),
    ]
    finalize_and_export_glb(objs, out_path, target_size_m=(0.38, 0.56, 0.48))


def gen_urinal(out_path: Path) -> None:
    reset_scene()
    porc = get_material("Porcelain")
    chrome = get_material("Chrome")
    objs = [
        add_beveled_box(
            "BackShield",
            (0.0, 0.11, 0.35),
            (0.36, 0.09, 0.66),
            bevel=0.035,
            segments=3,
            mat=porc,
        ),
        add_lathe(
            "CatchBasin",
            [(0.08, 0.04), (0.15, 0.12), (0.17, 0.22), (0.14, 0.26)],
            segments=20,
            center=(0.0, 0.0, 0.0),
            rx_scale=1.0,
            ry_scale=0.90,
            mat=porc,
        ),
        add_lathe(
            "FlushValve",
            [(0.025, 0.68), (0.025, 0.80), (0.018, 0.82)],
            segments=12,
            center=(0.0, 0.09, 0.0),
            mat=chrome,
        ),
    ]
    finalize_and_export_glb(objs, out_path, target_size_m=(0.38, 0.34, 0.82))


def gen_bathtub(out_path: Path, variant: str = "alcove") -> None:
    reset_scene()
    porc = get_material("Porcelain")
    chrome = get_material("Chrome")
    objs = []

    if variant == "freestanding":
        objs.append(
            add_stadium_shell(
                "FreeTubShell",
                1.68,
                0.80,
                0.58,
                wall_t=0.042,
                floor_t=0.065,
                rim_lip=0.025,
                segments=36,
                corner_ratio=0.72,
                backrest_slope=0.10,
                mat=porc,
            )
        )
        # Sculpted floor-mounted filler faucet behind tub
        objs.append(
            add_curved_tube(
                "FloorFiller",
                [(0.0, 0.43, 0.0), (0.0, 0.43, 0.72), (0.0, 0.32, 0.76), (0.0, 0.28, 0.69)],
                radius=0.014,
                mat=chrome,
            )
        )
        target = (1.68, 0.84, 0.76)
    elif variant == "corner":
        objs.append(
            add_stadium_shell(
                "CornerSoakingTub",
                1.48,
                1.48,
                0.56,
                wall_t=0.06,
                floor_t=0.06,
                rim_lip=0.022,
                segments=36,
                corner_ratio=0.55,
                backrest_slope=0.09,
                mat=porc,
            )
        )
        objs.append(
            add_lathe(
                "DrainRing",
                [(0.032, 0.061), (0.032, 0.066)],
                segments=16,
                center=(0.0, -0.15, 0.0),
                mat=chrome,
            )
        )
        _add_gooseneck_faucet(objs, 0.38, 0.56, 0.56, chrome)
        target = (1.524, 1.524, 0.58)
    else:
        # Alcove 60x30 tub: beveled apron skirt + rolled contoured oval inner basin + spout
        objs.append(
            add_beveled_box(
                "ApronSkirt",
                (0.0, 0.0, 0.22),
                (1.52, 0.76, 0.43),
                bevel=0.018,
                segments=3,
                mat=porc,
            )
        )
        objs.append(
            add_stadium_shell(
                "TubBasin",
                1.48,
                0.72,
                0.457,
                wall_t=0.055,
                floor_t=0.06,
                rim_lip=0.018,
                segments=32,
                corner_ratio=0.35,
                backrest_slope=0.08,
                mat=porc,
            )
        )
        objs.append(
            add_lathe(
                "Drain",
                [(0.03, 0.061), (0.03, 0.066)],
                segments=14,
                center=(-0.48, 0.0, 0.0),
                mat=chrome,
            )
        )
        objs.append(
            add_curved_tube(
                "TubSpout",
                [(-0.72, 0.0, 0.52), (-0.64, 0.0, 0.52), (-0.61, 0.0, 0.48)],
                radius=0.014,
                mat=chrome,
            )
        )
        target = (1.524, 0.762, 0.4572)

    finalize_and_export_glb(objs, out_path, target_size_m=target)


def gen_pedestal_sink(out_path: Path) -> None:
    reset_scene()
    porc = get_material("Porcelain")
    chrome = get_material("Chrome")
    objs = [
        add_lathe(
            "PedestalColumn",
            [(0.145, 0.0), (0.125, 0.08), (0.092, 0.42), (0.115, 0.68), (0.14, 0.74)],
            segments=24,
            center=(0.0, 0.04, 0.0),
            mat=porc,
        ),
        add_stadium_shell(
            "SinkBowl",
            0.56,
            0.48,
            0.16,
            wall_t=0.045,
            floor_t=0.04,
            rim_lip=0.02,
            segments=28,
            corner_ratio=0.55,
            backrest_slope=0.0,
            mat=porc,
        ),
    ]
    objs[-1].location = (0.0, 0.0, 0.70)
    _add_gooseneck_faucet(objs, 0.0, 0.18, 0.86, chrome)
    finalize_and_export_glb(objs, out_path, target_size_m=(0.5588, 0.4826, 0.8636))


def gen_vessel_sink(out_path: Path) -> None:
    reset_scene()
    porc = get_material("Porcelain")
    chrome = get_material("Chrome")
    objs = [
        add_lathe(
            "VesselBowl",
            [
                (0.11, 0.0),
                (0.17, 0.035),
                (0.21, 0.10),
                (0.22, 0.155),
                (0.20, 0.155),
                (0.185, 0.10),
                (0.145, 0.035),
                (0.02, 0.025),
            ],
            segments=28,
            rx_scale=1.15,
            ry_scale=0.95,
            cap_top=False,
            mat=porc,
        ),
    ]
    _add_gooseneck_faucet(objs, 0.0, 0.21, 0.0, chrome)
    finalize_and_export_glb(objs, out_path, target_size_m=(0.50, 0.45, 0.24))


def gen_farmhouse_apron_sink(out_path: Path) -> None:
    reset_scene()
    porc = get_material("Porcelain")
    chrome = get_material("Chrome")
    objs = [
        add_stadium_shell(
            "ApronBasin",
            0.82,
            0.54,
            0.25,
            wall_t=0.04,
            floor_t=0.035,
            rim_lip=0.016,
            segments=28,
            corner_ratio=0.18,
            backrest_slope=0.0,
            mat=porc,
        ),
        add_beveled_box(
            "CurvedApronFront",
            (0.0, -0.255, 0.125),
            (0.82, 0.04, 0.245),
            bevel=0.014,
            segments=3,
            mat=porc,
        ),
    ]
    _add_gooseneck_faucet(objs, 0.0, 0.22, 0.25, chrome)
    finalize_and_export_glb(objs, out_path, target_size_m=(0.838, 0.559, 0.44))


def gen_kitchen_or_utility_sink(out_path: Path, variant: str = "single") -> None:
    reset_scene()
    steel = get_material("StainlessSteel")
    chrome = get_material("Chrome")
    objs = []
    if variant == "double":
        objs.append(
            add_beveled_box(
                "SinkDeck", (0.0, 0.0, 0.21), (0.84, 0.56, 0.025), bevel=0.008, mat=steel
            )
        )
        for bx in (-0.20, 0.20):
            s = add_stadium_shell(
                "Bowl",
                0.36,
                0.42,
                0.22,
                wall_t=0.018,
                floor_t=0.02,
                rim_lip=0.008,
                segments=24,
                corner_ratio=0.22,
                backrest_slope=0.0,
                mat=steel,
            )
            s.location = (bx, -0.02, 0.0)
            objs.append(s)
        _add_gooseneck_faucet(objs, 0.0, 0.22, 0.22, chrome)
        target = (0.8382, 0.5588, 0.44)
    elif variant == "utility":
        objs.append(
            add_stadium_shell(
                "UtilityTub",
                0.60,
                0.54,
                0.34,
                wall_t=0.028,
                floor_t=0.03,
                rim_lip=0.015,
                segments=24,
                corner_ratio=0.25,
                backrest_slope=0.0,
                mat=get_material("Porcelain"),
            )
        )
        objs[-1].location = (0.0, 0.0, 0.52)
        for lx in (-0.25, 0.25):
            for ly in (-0.22, 0.22):
                objs.append(
                    add_beveled_box(
                        "Leg", (lx, ly, 0.26), (0.04, 0.04, 0.52), bevel=0.006, mat=steel
                    )
                )
        _add_gooseneck_faucet(objs, 0.0, 0.22, 0.86, chrome)
        target = (0.6096, 0.5588, 0.8636)
    else:
        objs.append(
            add_stadium_shell(
                "SingleBowl",
                0.64,
                0.54,
                0.23,
                wall_t=0.024,
                floor_t=0.022,
                rim_lip=0.010,
                segments=26,
                corner_ratio=0.22,
                backrest_slope=0.0,
                mat=steel,
            )
        )
        _add_gooseneck_faucet(objs, 0.0, 0.22, 0.23, chrome)
        target = (0.635, 0.5588, 0.44)

    finalize_and_export_glb(objs, out_path, target_size_m=target)


def gen_towel_warmer(out_path: Path) -> None:
    reset_scene()
    chrome = get_material("Chrome")
    objs = []
    for sx in (-0.24, 0.24):
        objs.append(
            add_curved_tube(
                "SideRail",
                [(sx, 0.0, 0.0), (sx, 0.0, 1.05)],
                radius=0.014,
                mat=chrome,
            )
        )
        for bz in (0.14, 0.92):
            objs.append(
                add_curved_tube(
                    "Bracket",
                    [(sx, 0.0, bz), (sx, 0.09, bz)],
                    radius=0.011,
                    mat=chrome,
                )
            )
    for idx in range(7):
        rz = 0.14 + idx * 0.13
        objs.append(
            add_curved_tube(
                f"Bar{idx}",
                [(-0.24, 0.0, rz), (0.0, -0.012, rz), (0.24, 0.0, rz)],
                radius=0.010,
                mat=chrome,
            )
        )
    finalize_and_export_glb(objs, out_path, target_size_m=(0.54, 0.11, 1.05))


def generate_all(assets_root: Path) -> list[str]:
    """Generate all 14 sculpted plumbing/bath `.glb` assets."""
    out_dir = assets_root / "plumbing"
    specs = [
        ("toilet", lambda p: gen_toilet(p, wall_hung=False)),
        ("toilet_wall_hung", lambda p: gen_toilet(p, wall_hung=True)),
        ("bidet", gen_bidet),
        ("urinal", gen_urinal),
        ("bathtub", lambda p: gen_bathtub(p, variant="alcove")),
        ("bathtub_freestanding", lambda p: gen_bathtub(p, variant="freestanding")),
        ("bathtub_corner_soaking", lambda p: gen_bathtub(p, variant="corner")),
        ("pedestal_sink", gen_pedestal_sink),
        ("vessel_sink", gen_vessel_sink),
        ("farmhouse_apron_sink", gen_farmhouse_apron_sink),
        ("kitchen_sink_single", lambda p: gen_kitchen_or_utility_sink(p, "single")),
        ("kitchen_sink_double", lambda p: gen_kitchen_or_utility_sink(p, "double")),
        ("utility_sink", lambda p: gen_kitchen_or_utility_sink(p, "utility")),
        ("towel_warmer", gen_towel_warmer),
    ]
    built: list[str] = []
    for name, fn in specs:
        fn(out_dir / f"{name}.glb")
        built.append(name)
    return built
