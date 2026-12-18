"""Headless MaterialCraft 0.5.0 procedural PBR texture generator for EstiSketch.

Drives ``materialcraft-cli mcp --headless`` over stdio JSON-RPC to build isolated
``.sbs`` material graphs under ``tools/material_pipeline/graphs/`` and export
seamless 512x512 8-bit RGB PNG maps (``albedo.png``, ``normal.png``,
``roughness.png``) under ``src/EstiSketch/textures/<id>/``.

All exported normal maps use the **OpenGL (+Y up)** tangent-space convention.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from typing import Any

from PIL import Image, ImageDraw, ImageStat

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_TEXTURES_DIR = REPO_ROOT / "src" / "EstiSketch" / "textures"
DEFAULT_GRAPHS_DIR = Path(__file__).resolve().parent / "graphs"
TEXTURE_SIZE = 512
MAX_TOTAL_BYTES = 10 * 1024 * 1024  # 10 MB bundle budget


@dataclass(frozen=True)
class MaterialSpec:
    """Metadata and validation bounds for one generated structural PBR material."""

    id: str
    name: str
    category: str
    tile_scale_m: float
    tintable: bool
    roughness_range: tuple[float, float]
    description: str


MATERIAL_SPECS: tuple[MaterialSpec, ...] = (
    MaterialSpec(
        id="brick",
        name="Architectural Running-Bond Brick",
        category="Wall & Masonry",
        tile_scale_m=1.2,
        tintable=False,
        roughness_range=(0.55, 0.96),
        description="Warm red-terracotta running-bond masonry with recessed mortar.",
    ),
    MaterialSpec(
        id="siding",
        name="Horizontal Lap Siding",
        category="Wall & Exterior",
        tile_scale_m=1.2,
        tintable=True,
        roughness_range=(0.50, 0.85),
        description="Beveled clapboard exterior siding with subtle horizontal wood grain.",
    ),
    MaterialSpec(
        id="stone",
        name="Stacked Fieldstone Veneer",
        category="Wall & Masonry",
        tile_scale_m=1.5,
        tintable=False,
        roughness_range=(0.68, 0.97),
        description="Natural ashlar fieldstone masonry with chiseled relief and mortar.",
    ),
    MaterialSpec(
        id="stucco",
        name="Troweled Architectural Stucco",
        category="Wall & Exterior",
        tile_scale_m=1.5,
        tintable=True,
        roughness_range=(0.75, 0.97),
        description="Fine sand-float troweled stucco plaster finish.",
    ),
    MaterialSpec(
        id="shingle",
        name="Architectural Asphalt Shingles",
        category="Roofing",
        tile_scale_m=1.2,
        tintable=False,
        roughness_range=(0.72, 0.97),
        description="Dimensional charcoal-slate asphalt roof shingles with mineral grit.",
    ),
    MaterialSpec(
        id="roof_metal",
        name="Standing-Seam Metal Roof",
        category="Roofing",
        tile_scale_m=1.2,
        tintable=True,
        roughness_range=(0.24, 0.55),
        description="Standing-seam architectural metal panels with fine brushed sheen.",
    ),
    MaterialSpec(
        id="wood_plank",
        name="Warm White Oak Flooring",
        category="Flooring",
        tile_scale_m=1.5,
        tintable=False,
        roughness_range=(0.35, 0.72),
        description="Natural white oak hardwood planks with flowing grain and bevel seams.",
    ),
    MaterialSpec(
        id="vinyl_plank",
        name="Modern Greige Vinyl Plank",
        category="Flooring",
        tile_scale_m=1.5,
        tintable=False,
        roughness_range=(0.34, 0.65),
        description="Wide luxury vinyl planks with matte-satin embossed oak grain.",
    ),
    MaterialSpec(
        id="tile_ceramic",
        name="Ceramic Grid Floor Tile",
        category="Flooring & Wall",
        tile_scale_m=1.2,
        tintable=True,
        roughness_range=(0.25, 0.92),
        description="4x4 square satin ceramic tiles with recessed matte grout.",
    ),
    MaterialSpec(
        id="tile_hex",
        name="Hexagonal Mosaic Tile",
        category="Flooring & Wall",
        tile_scale_m=1.0,
        tintable=True,
        roughness_range=(0.25, 0.92),
        description="Seamless hexagonal mosaic tiles with recessed grout joints.",
    ),
    MaterialSpec(
        id="concrete",
        name="Poured Architectural Concrete",
        category="Foundation & Floor",
        tile_scale_m=2.0,
        tintable=False,
        roughness_range=(0.65, 0.98),
        description="Troweled poured concrete with subtle aggregate mottling and pores.",
    ),
    MaterialSpec(
        id="carpet_plush",
        name="Plush Tufted Carpet",
        category="Flooring",
        tile_scale_m=0.8,
        tintable=True,
        roughness_range=(0.82, 0.99),
        description="Soft cut-pile residential carpet with fine tufted micro-relief.",
    ),
)


class MaterialCraftClient:
    """Synchronous stdio JSON-RPC client for ``materialcraft-cli mcp --headless``."""

    def __init__(self, cli_path: Path, root_dir: Path) -> None:
        self._cli_path = cli_path
        self._root_dir = root_dir
        self._proc: subprocess.Popen[str] | None = None
        self._req_id = 0

    def __enter__(self) -> MaterialCraftClient:
        self._proc = subprocess.Popen(
            [
                str(self._cli_path),
                "mcp",
                "--headless",
                "--read-root",
                str(self._root_dir),
                "--write-root",
                str(self._root_dir),
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self._call(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "estisketch-material-pipeline", "version": "1.0"},
            },
        )
        self._notify("notifications/initialized")
        return self

    def __exit__(self, *_exc: object) -> None:
        if self._proc is None:
            return
        if self._proc.stdin is not None:
            try:
                self._proc.stdin.close()
            except OSError:
                pass
        try:
            self._proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            self._proc.kill()
            self._proc.wait()
        self._proc = None

    def _notify(self, method: str) -> None:
        assert self._proc is not None and self._proc.stdin is not None
        self._proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": method}) + "\n")
        self._proc.stdin.flush()

    def _call(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        assert self._proc is not None
        assert self._proc.stdin is not None and self._proc.stdout is not None
        self._req_id += 1
        req_id = self._req_id
        payload: dict[str, Any] = {"jsonrpc": "2.0", "id": req_id, "method": method}
        if params is not None:
            payload["params"] = params
        self._proc.stdin.write(json.dumps(payload) + "\n")
        self._proc.stdin.flush()
        while True:
            line = self._proc.stdout.readline()
            if not line:
                stderr_out = self._proc.stderr.read() if self._proc.stderr else ""
                raise RuntimeError(f"materialcraft-cli MCP EOF (stderr: {stderr_out.strip()})")
            msg = json.loads(line)
            if msg.get("id") == req_id:
                if "error" in msg and msg["error"] is not None:
                    raise RuntimeError(f"MCP error for {method}: {msg['error']}")
                return msg

    def tool(self, name: str, arguments: dict[str, Any]) -> Any:
        """Invoke an MCP tool and decode its JSON text payload."""
        resp = self._call("tools/call", {"name": name, "arguments": arguments})
        result = resp["result"]
        text = result["content"][0]["text"]
        if result.get("isError"):
            raise RuntimeError(f"MCP tool '{name}' failed: {text}")
        return json.loads(text)


def _srgb_to_linear(c: float) -> float:
    """Convert an sRGB channel in ``0.0..=1.0`` to linear light."""
    c = max(0.0, min(1.0, c))
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


class GraphBuilder:
    """Helper accumulating ``command_batch`` steps on a fresh ``new pbr`` graph.

    A fresh ``materialcraft-cli new pbr`` graph allocates node IDs 1..12:
    output nodes are 2 (basecolor), 4 (normal), 6 (roughness), 8 (metallic),
    10 (height), and 12 (ambientocclusion). Newly added nodes are assigned
    sequential IDs starting at 13.
    """

    OUT_BASECOLOR = 2
    OUT_NORMAL = 4
    OUT_ROUGHNESS = 6
    OUT_METALLIC = 8

    def __init__(self) -> None:
        self._next_id = 13
        self.steps: list[dict[str, Any]] = []

    def add_node(
        self,
        node_def: str,
        pos: tuple[float, float] = (0.0, 0.0),
        params: dict[str, Any] | None = None,
    ) -> int:
        """Queue an atomic node creation and optional parameter assignments."""
        nid = self._next_id
        self._next_id += 1
        self.steps.append(
            {
                "id": "graph.node.add",
                "params": {"def": node_def, "at": [pos[0], pos[1]]},
            }
        )
        if params:
            for k, v in params.items():
                self.set_param(nid, k, v)
        return nid

    def add_library(
        self,
        entry: str,
        pos: tuple[float, float] = (0.0, 0.0),
        params: dict[str, Any] | None = None,
    ) -> int:
        """Queue a library generator/material instance creation."""
        nid = self._next_id
        self._next_id += 1
        self.steps.append(
            {
                "id": "library.add",
                "params": {"entry": entry, "at": [pos[0], pos[1]]},
            }
        )
        if params:
            for k, v in params.items():
                self.set_param(nid, k, v)
        return nid

    def set_param(self, node_id: int, param: str, value: Any) -> None:
        """Set a parameter value on a queued node."""
        self.steps.append(
            {
                "id": "graph.node.param",
                "params": {"id": node_id, "param": param, "value": value},
            }
        )

    def connect(
        self,
        src_id: int,
        to_id: int,
        src_port: str = "output",
        to_port: str = "input",
    ) -> None:
        """Connect ``src_id.src_port`` to ``to_id.to_port``."""
        self.steps.append(
            {
                "id": "graph.connect",
                "params": {
                    "from": src_id,
                    "fromPort": src_port,
                    "to": to_id,
                    "toPort": to_port,
                },
            }
        )

    def add_levels_range(
        self,
        src_id: int,
        out_low: float,
        out_high: float,
        in_low: float = 0.0,
        in_high: float = 1.0,
        pos: tuple[float, float] = (0.0, 0.0),
        src_port: str = "output",
    ) -> int:
        """Remap a grayscale node output into ``[out_low, out_high]``."""
        lid = self.add_node(
            "levels",
            pos,
            {
                "in_low": [in_low, in_low, in_low, 0.0],
                "in_high": [in_high, in_high, in_high, 1.0],
                "out_low": [out_low, out_low, out_low, 0.0],
                "out_high": [out_high, out_high, out_high, 1.0],
            },
        )
        self.connect(src_id, lid, src_port=src_port, to_port="input")
        return lid

    def add_gradient_map(
        self,
        src_id: int,
        stops: list[tuple[float, tuple[float, float, float]]],
        pos: tuple[float, float] = (0.0, 0.0),
        color_mode: bool = True,
        src_port: str = "output",
    ) -> int:
        """Map a grayscale node output through an RGB color gradient."""
        keys = [
            {
                "pos": p,
                "color": [
                    _srgb_to_linear(r) if color_mode else r,
                    _srgb_to_linear(g) if color_mode else g,
                    _srgb_to_linear(b) if color_mode else b,
                    1.0,
                ],
                "midpoint": 0.5,
            }
            for p, (r, g, b) in stops
        ]
        gid = self.add_node(
            "gradient_map",
            pos,
            {
                "gradient": {"t": "gradient", "v": {"keys": keys}},
                "interpolation": 1,  # Smooth
                "color_mode": color_mode,
            },
        )
        self.connect(src_id, gid, src_port=src_port, to_port="input")
        return gid

    def add_normal(
        self,
        height_id: int,
        intensity: float,
        pos: tuple[float, float] = (0.0, 0.0),
        src_port: str = "output",
    ) -> int:
        """Convert a height map to an OpenGL (+Y up) tangent-space normal map."""
        nid = self.add_node(
            "normal",
            pos,
            {
                "intensity": intensity,
                "opengl": True,
                "height_alpha": False,
            },
        )
        self.connect(height_id, nid, src_port=src_port, to_port="input")
        return nid

    def add_blend(
        self,
        fg_id: int,
        bg_id: int,
        mode: int = 0,
        opacity: float = 1.0,
        mask_id: int | None = None,
        fg_port: str = "output",
        bg_port: str = "output",
        mask_port: str = "output",
        pos: tuple[float, float] = (0.0, 0.0),
    ) -> int:
        """Blend ``fg_id`` over ``bg_id`` with optional mask."""
        bid = self.add_node("blend", pos, {"mode": mode, "opacity": opacity})
        self.connect(fg_id, bid, src_port=fg_port, to_port="foreground")
        self.connect(bg_id, bid, src_port=bg_port, to_port="background")
        if mask_id is not None:
            self.connect(mask_id, bid, src_port=mask_port, to_port="mask")
        return bid


def _build_brick(gb: GraphBuilder) -> None:
    bricks = gb.add_library(
        "sbs://materials/pbr/bricks_001.sbs#bricks_001",
        (-260, 0),
        {
            "normal_format": 0,  # OpenGL +Y
            "normal_intensity": 0.65,
            "Bricks_Depth": 0.65,
            "bricks_amount_x": 4,
            "bricks_amount_y": 8,
            "bricks_01_color": [0.64, 0.27, 0.19],
            "bricks_02_color": [0.46, 0.20, 0.15],
            "concrete_color": [0.74, 0.71, 0.66],
            "age": 0.35,
            "bricks_balance": 0.42,
        },
    )
    gb.connect(bricks, gb.OUT_BASECOLOR, src_port="basecolor")
    gb.connect(bricks, gb.OUT_NORMAL, src_port="normal")
    gb.connect(bricks, gb.OUT_ROUGHNESS, src_port="roughness")


def _build_siding(gb: GraphBuilder) -> None:
    boards = gb.add_library(
        "sbs://pattern_brick_generator.sbs#brick_generator",
        (-560, 0),
        {
            "Bricks": [1, 8],
            "Offset": [0.0, 0.0],
            "Gap": [0.0, 0.035],
            "Bevel": [0.0, 0.12, 0.0, 0.0],
            "Slope": [0.0, 0.75, 0.0, 0.0],
            "Height": [0.88, 1.0, 0.10, 0.0],
        },
    )
    grain = gb.add_library(
        "sbs://noise_directional_noise_1_v2.sbs#directional_noise_1",
        (-560, 220),
        {"angle": 0.0, "scale": 4, "disorder": 0.28},
    )
    height = gb.add_blend(
        grain,
        boards,
        mode=11,  # Soft light
        opacity=0.14,
        bg_port="Bricks_Generator",
        pos=(-260, 60),
    )
    albedo = gb.add_levels_range(height, 0.70, 0.92, in_low=0.15, in_high=1.0, pos=(-40, -120))
    normal = gb.add_normal(height, 2.4, pos=(-40, 80))
    rough = gb.add_levels_range(height, 0.76, 0.58, in_low=0.15, in_high=1.0, pos=(-40, 260))
    gb.connect(albedo, gb.OUT_BASECOLOR)
    gb.connect(normal, gb.OUT_NORMAL)
    gb.connect(rough, gb.OUT_ROUGHNESS)


def _build_stone(gb: GraphBuilder) -> None:
    stones = gb.add_library(
        "sbs://pattern_brick_generator.sbs#brick_generator",
        (-740, -100),
        {
            "Bricks": [2, 6],
            "Offset": [0.38, 0.0],
            "Gap": [0.025, 0.035],
            "Bevel": [0.14, 0.14, 0.0, 0.0],
            "Height": [0.80, 1.0, 0.40, 0.0],
        },
    )
    warp_noise = gb.add_library(
        "sbs://noise_perlin_noise_v2.sbs#perlin_noise",
        (-740, 160),
        {"scale": 14, "disorder": 0.45},
    )
    warped = gb.add_node("warp", (-480, -40), {"intensity": 0.55})
    gb.connect(stones, warped, src_port="Bricks_Generator", to_port="input")
    gb.connect(warp_noise, warped, to_port="gradient")

    rock = gb.add_library(
        "sbs://noise_fractal_sum_1_v2.sbs#fractal_sum_1",
        (-480, 200),
        {"disorder": 0.5},
    )
    height = gb.add_blend(rock, warped, mode=11, opacity=0.45, pos=(-240, 40))
    albedo = gb.add_gradient_map(
        height,
        [
            (0.00, (0.34, 0.33, 0.31)),
            (0.16, (0.40, 0.38, 0.35)),
            (0.28, (0.48, 0.45, 0.40)),
            (0.60, (0.61, 0.58, 0.52)),
            (0.90, (0.72, 0.69, 0.63)),
        ],
        pos=(0, -120),
    )
    normal = gb.add_normal(height, 3.0, pos=(0, 80))
    rough = gb.add_levels_range(height, 0.94, 0.76, pos=(0, 260))
    gb.connect(albedo, gb.OUT_BASECOLOR)
    gb.connect(normal, gb.OUT_NORMAL)
    gb.connect(rough, gb.OUT_ROUGHNESS)


def _build_stucco(gb: GraphBuilder) -> None:
    macro = gb.add_library(
        "sbs://noise_perlin_noise_v2.sbs#perlin_noise",
        (-620, -100),
        {"scale": 12, "disorder": 0.5},
    )
    trowel = gb.add_library(
        "sbs://noise_fractal_sum_1_v2.sbs#fractal_sum_1",
        (-620, 120),
        {"disorder": 0.65},
    )
    sand = gb.add_library(
        "sbs://noise_gaussian_noise_v2.sbs#gaussian_noise",
        (-620, 320),
        {"scale": 64, "disorder": 0.45},
    )
    sand_soft = gb.add_node("blur", (-400, 320), {"intensity": 0.35})
    gb.connect(sand, sand_soft)

    base = gb.add_blend(trowel, macro, mode=11, opacity=0.55, pos=(-340, 0))
    height = gb.add_blend(sand_soft, base, mode=11, opacity=0.55, pos=(-140, 80))
    albedo = gb.add_levels_range(height, 0.74, 0.94, pos=(40, -120))
    normal = gb.add_normal(height, 2.2, pos=(40, 80))
    rough = gb.add_levels_range(height, 0.94, 0.82, pos=(40, 260))
    gb.connect(albedo, gb.OUT_BASECOLOR)
    gb.connect(normal, gb.OUT_NORMAL)
    gb.connect(rough, gb.OUT_ROUGHNESS)


def _build_shingle(gb: GraphBuilder) -> None:
    tabs = gb.add_library(
        "sbs://pattern_brick_generator.sbs#brick_generator",
        (-620, -80),
        {
            "Bricks": [3, 9],
            "Offset": [0.36, 0.0],
            "Gap": [0.015, 0.055],
            "Bevel": [0.03, 0.10, 0.0, 0.0],
            "Slope": [0.0, 0.25, 0.0, 0.0],
            "Height": [0.82, 1.0, 0.30, 0.0],
        },
    )
    grit_coarse = gb.add_library(
        "sbs://noise_fractal_sum_1_v2.sbs#fractal_sum_1",
        (-620, 140),
        {"disorder": 0.4},
    )
    grit_fine = gb.add_library(
        "sbs://noise_gaussian_noise_v2.sbs#gaussian_noise",
        (-620, 320),
        {"scale": 64, "disorder": 0.5},
    )
    grit = gb.add_blend(grit_fine, grit_coarse, mode=11, opacity=0.45, pos=(-380, 200))
    height = gb.add_blend(
        grit,
        tabs,
        mode=11,
        opacity=0.28,
        bg_port="Bricks_Generator",
        pos=(-180, 40),
    )
    albedo = gb.add_gradient_map(
        height,
        [
            (0.00, (0.12, 0.13, 0.15)),
            (0.25, (0.19, 0.20, 0.22)),
            (0.65, (0.26, 0.27, 0.30)),
            (1.00, (0.35, 0.36, 0.39)),
        ],
        pos=(40, -120),
    )
    normal = gb.add_normal(height, 2.8, pos=(40, 80))
    rough = gb.add_levels_range(height, 0.94, 0.78, pos=(40, 260))
    gb.connect(albedo, gb.OUT_BASECOLOR)
    gb.connect(normal, gb.OUT_NORMAL)
    gb.connect(rough, gb.OUT_ROUGHNESS)


def _build_roof_metal(gb: GraphBuilder) -> None:
    seams_inv = gb.add_library(
        "sbs://pattern_brick_generator.sbs#brick_generator",
        (-640, -60),
        {
            "Bricks": [3, 1],
            "Offset": [0.0, 0.0],
            "Gap": [0.07, 0.0],
            "Bevel": [0.05, 0.0, 0.0, 0.0],
            "Height": [1.0, 1.0, 0.0, 0.0],
        },
    )
    # Invert brick_generator so vertical seams are raised standing ribs (1.0) above flat pans (0.1).
    seams = gb.add_levels_range(
        seams_inv,
        0.95,
        0.10,
        pos=(-420, -60),
        src_port="Bricks_Generator",
    )
    brush = gb.add_library(
        "sbs://noise_directional_noise_1_v2.sbs#directional_noise_1",
        (-640, 180),
        {"angle": 0.5, "scale": 6, "disorder": 0.15},
    )
    height = gb.add_blend(brush, seams, mode=11, opacity=0.06, pos=(-200, 40))
    albedo = gb.add_levels_range(height, 0.65, 0.88, pos=(20, -120))
    normal = gb.add_normal(height, 2.8, pos=(20, 80))
    rough = gb.add_levels_range(seams, 0.30, 0.46, pos=(20, 260))
    gb.connect(albedo, gb.OUT_BASECOLOR)
    gb.connect(normal, gb.OUT_NORMAL)
    gb.connect(rough, gb.OUT_ROUGHNESS)


def _build_wood_family(
    gb: GraphBuilder,
    *,
    bricks: tuple[int, int],
    offset_x: float,
    gap: float,
    bevel: float,
    grain_scale_y: float,
    warp_intensity: float,
    stops: list[tuple[float, tuple[float, float, float]]],
    rough_range: tuple[float, float],
    normal_intensity: float,
) -> None:
    planks = gb.add_library(
        "sbs://pattern_brick_generator.sbs#brick_generator",
        (-860, -100),
        {
            "Bricks": [bricks[0], bricks[1]],
            "Offset": [offset_x, 0.0],
            "Gap": [gap, gap],
            "Bevel": [bevel, bevel, 0.0, 0.0],
            "Height": [0.84, 1.0, 0.18, 0.0],
        },
    )
    raw_grain = gb.add_library(
        "sbs://noise_directional_noise_1_v2.sbs#directional_noise_1",
        (-860, 140),
        {"angle": 0.0, "scale": 4, "disorder": 0.45},
    )
    stretched_grain = gb.add_node(
        "transformation",
        (-660, 140),
        {"matrix": [1.0, 0.0, 0.0, grain_scale_y]},
    )
    gb.connect(raw_grain, stretched_grain)
    cathedral = gb.add_library(
        "sbs://noise_perlin_noise_v2.sbs#perlin_noise",
        (-660, 320),
        {"scale": 8, "disorder": 0.35},
    )
    grain = gb.add_node("warp", (-440, 180), {"intensity": warp_intensity})
    gb.connect(stretched_grain, grain, to_port="input")
    gb.connect(cathedral, grain, to_port="gradient")

    height = gb.add_blend(
        grain,
        planks,
        mode=3,  # Multiply subtle fine grain streaks onto planks
        opacity=0.28,
        bg_port="Bricks_Generator",
        pos=(-220, 40),
    )
    albedo = gb.add_gradient_map(height, stops, pos=(20, -120))
    normal = gb.add_normal(height, normal_intensity, pos=(20, 80))
    rough = gb.add_levels_range(height, rough_range[1], rough_range[0], pos=(20, 260))
    gb.connect(albedo, gb.OUT_BASECOLOR)
    gb.connect(normal, gb.OUT_NORMAL)
    gb.connect(rough, gb.OUT_ROUGHNESS)


def _build_wood_plank(gb: GraphBuilder) -> None:
    _build_wood_family(
        gb,
        bricks=(2, 10),
        offset_x=0.37,
        gap=0.008,
        bevel=0.02,
        grain_scale_y=4.0,
        warp_intensity=2.4,
        stops=[
            (0.00, (0.22, 0.14, 0.09)),
            (0.18, (0.44, 0.30, 0.18)),
            (0.50, (0.64, 0.47, 0.30)),
            (0.82, (0.76, 0.59, 0.40)),
            (1.00, (0.83, 0.67, 0.48)),
        ],
        rough_range=(0.40, 0.60),
        normal_intensity=1.9,
    )


def _build_vinyl_plank(gb: GraphBuilder) -> None:
    _build_wood_family(
        gb,
        bricks=(2, 8),
        offset_x=0.42,
        gap=0.007,
        bevel=0.018,
        grain_scale_y=5.0,
        warp_intensity=1.8,
        stops=[
            (0.00, (0.24, 0.21, 0.18)),
            (0.18, (0.46, 0.41, 0.36)),
            (0.50, (0.62, 0.57, 0.51)),
            (0.82, (0.72, 0.68, 0.62)),
            (1.00, (0.79, 0.75, 0.69)),
        ],
        rough_range=(0.38, 0.54),
        normal_intensity=1.5,
    )


def _build_tile_ceramic(gb: GraphBuilder) -> None:
    grid = gb.add_library(
        "sbs://pattern_brick_generator.sbs#brick_generator",
        (-620, -60),
        {
            "Bricks": [4, 4],
            "Offset": [0.0, 0.0],
            "Gap": [0.035, 0.035],
            "Bevel": [0.05, 0.05, 0.0, 0.0],
            "Height": [0.94, 1.0, 0.06, 0.0],
        },
    )
    speckle = gb.add_library(
        "sbs://noise_fractal_sum_1_v2.sbs#fractal_sum_1",
        (-620, 160),
        {"disorder": 0.2},
    )
    height = gb.add_blend(
        speckle,
        grid,
        mode=11,
        opacity=0.08,
        bg_port="Bricks_Generator",
        pos=(-340, 40),
    )
    albedo = gb.add_gradient_map(
        height,
        [
            (0.00, (0.66, 0.66, 0.65)),
            (0.25, (0.72, 0.72, 0.71)),
            (0.45, (0.88, 0.88, 0.87)),
            (1.00, (0.96, 0.96, 0.95)),
        ],
        pos=(-40, -120),
    )
    normal = gb.add_normal(height, 2.4, pos=(-40, 80))
    rough = gb.add_gradient_map(
        height,
        [
            (0.00, (0.88, 0.88, 0.88)),
            (0.32, (0.84, 0.84, 0.84)),
            (0.48, (0.36, 0.36, 0.36)),
            (1.00, (0.28, 0.28, 0.28)),
        ],
        pos=(-40, 260),
        color_mode=False,
    )
    gb.connect(albedo, gb.OUT_BASECOLOR)
    gb.connect(normal, gb.OUT_NORMAL)
    gb.connect(rough, gb.OUT_ROUGHNESS)


def _build_tile_hex(gb: GraphBuilder) -> None:
    hex_grid = gb.add_library(
        "sbs://pattern_alveolus.sbs#alveolus",
        (-680, -60),
        {"Tiling": 4, "Interstice_Width": 0.10, "Gradient_Filled_Cells": True},
    )
    tone_var = gb.add_library(
        "sbs://noise_perlin_noise_v2.sbs#perlin_noise",
        (-680, 160),
        {"scale": 10, "disorder": 0.35},
    )
    height_raw = gb.add_levels_range(
        hex_grid,
        0.0,
        1.0,
        in_low=0.02,
        in_high=0.22,
        pos=(-440, -60),
    )
    height = gb.add_blend(tone_var, height_raw, mode=11, opacity=0.08, pos=(-220, 20))

    albedo = gb.add_gradient_map(
        height,
        [
            (0.00, (0.62, 0.62, 0.61)),
            (0.20, (0.68, 0.68, 0.67)),
            (0.45, (0.87, 0.87, 0.86)),
            (1.00, (0.96, 0.96, 0.95)),
        ],
        pos=(40, -120),
    )
    normal = gb.add_normal(height, 2.4, pos=(40, 80))
    rough = gb.add_gradient_map(
        height,
        [
            (0.00, (0.88, 0.88, 0.88)),
            (0.28, (0.84, 0.84, 0.84)),
            (0.50, (0.36, 0.36, 0.36)),
            (1.00, (0.28, 0.28, 0.28)),
        ],
        pos=(40, 260),
        color_mode=False,
    )
    gb.connect(albedo, gb.OUT_BASECOLOR)
    gb.connect(normal, gb.OUT_NORMAL)
    gb.connect(rough, gb.OUT_ROUGHNESS)


def _build_concrete(gb: GraphBuilder) -> None:
    conc = gb.add_library(
        "sbs://materials/pbr/concrete_010.sbs#concrete_010",
        (-260, 0),
        {
            "normal_format": 0,  # OpenGL +Y
            "normal_intensity": 0.55,
            "concrete_color": [0.64, 0.64, 0.61],
            "bumps": 0.35,
            "cracks": 0.15,
            "dirtiness": 0.18,
        },
    )
    gb.connect(conc, gb.OUT_BASECOLOR, src_port="basecolor")
    gb.connect(conc, gb.OUT_NORMAL, src_port="normal")
    gb.connect(conc, gb.OUT_ROUGHNESS, src_port="roughness")


def _build_carpet_plush(gb: GraphBuilder) -> None:
    macro = gb.add_library(
        "sbs://noise_perlin_noise_v2.sbs#perlin_noise",
        (-620, -100),
        {"scale": 18, "disorder": 0.45},
    )
    tufts = gb.add_library(
        "sbs://noise_fur_1.sbs#fur_1",
        (-620, 120),
        {"scale": 8, "disorder": 0.45},
    )
    pile = gb.add_library(
        "sbs://noise_gaussian_noise_v2.sbs#gaussian_noise",
        (-620, 320),
        {"scale": 64, "disorder": 0.55},
    )
    blend1 = gb.add_blend(tufts, macro, mode=11, opacity=0.60, pos=(-340, 0))
    height = gb.add_blend(pile, blend1, mode=11, opacity=0.60, pos=(-140, 80))

    albedo = gb.add_levels_range(height, 0.70, 0.92, pos=(60, -120))
    normal = gb.add_normal(height, 2.2, pos=(60, 80))
    rough = gb.add_levels_range(height, 0.96, 0.86, pos=(60, 260))
    gb.connect(albedo, gb.OUT_BASECOLOR)
    gb.connect(normal, gb.OUT_NORMAL)
    gb.connect(rough, gb.OUT_ROUGHNESS)


GRAPH_BUILDERS = {
    "brick": _build_brick,
    "siding": _build_siding,
    "stone": _build_stone,
    "stucco": _build_stucco,
    "shingle": _build_shingle,
    "roof_metal": _build_roof_metal,
    "wood_plank": _build_wood_plank,
    "vinyl_plank": _build_vinyl_plank,
    "tile_ceramic": _build_tile_ceramic,
    "tile_hex": _build_tile_hex,
    "concrete": _build_concrete,
    "carpet_plush": _build_carpet_plush,
}


def _find_cli(explicit_cli: str | None) -> Path:
    candidates: list[Path] = []
    if explicit_cli:
        candidates.append(Path(explicit_cli))
    env_cli = os.environ.get("MATERIALCRAFT_CLI", "").strip()
    if env_cli:
        candidates.append(Path(env_cli))
    which_cli = shutil.which("materialcraft-cli")
    if which_cli:
        candidates.append(Path(which_cli))
    for path in candidates:
        if path.is_file():
            return path
    raise FileNotFoundError(
        "materialcraft-cli not found. Pass --cli /path/to/materialcraft-cli "
        "or set MATERIALCRAFT_CLI."
    )


def _normalize_png_to_rgb8(src: Path, dst: Path) -> None:
    """Convert exported PNG to exact 512x512 8-bit RGB PNG (color type 2)."""
    with Image.open(src) as img:
        rgb = img.convert("RGB")
        if rgb.size != (TEXTURE_SIZE, TEXTURE_SIZE):
            rgb = rgb.resize((TEXTURE_SIZE, TEXTURE_SIZE), Image.Resampling.LANCZOS)
        dst.parent.mkdir(parents=True, exist_ok=True)
        rgb.save(dst, format="PNG", optimize=True)


def _validate_material_maps(spec: MaterialSpec, mat_dir: Path) -> dict[str, Any]:
    """Validate dimensions, color mode, and non-degenerate channel statistics."""
    albedo_p = mat_dir / "albedo.png"
    normal_p = mat_dir / "normal.png"
    rough_p = mat_dir / "roughness.png"
    for p in (albedo_p, normal_p, rough_p):
        if not p.is_file():
            raise RuntimeError(f"{spec.id}: missing exported map {p}")

    with Image.open(albedo_p) as im_a:
        if im_a.size != (TEXTURE_SIZE, TEXTURE_SIZE) or im_a.mode != "RGB":
            raise RuntimeError(f"{spec.id} albedo invalid: {im_a.size} {im_a.mode}")
        a_stat = ImageStat.Stat(im_a)
        a_std = max(a_stat.stddev)
        if a_std <= 1.0:
            raise RuntimeError(f"{spec.id} albedo appears flat (stddev={a_std:.2f})")

    with Image.open(normal_p) as im_n:
        if im_n.size != (TEXTURE_SIZE, TEXTURE_SIZE) or im_n.mode != "RGB":
            raise RuntimeError(f"{spec.id} normal invalid: {im_n.size} {im_n.mode}")
        n_stat = ImageStat.Stat(im_n)
        z_mean = n_stat.mean[2]
        xy_std = max(n_stat.stddev[0], n_stat.stddev[1])
        if z_mean <= 180.0 or xy_std <= 1.0:
            raise RuntimeError(
                f"{spec.id} normal invalid (z_mean={z_mean:.1f}, xy_std={xy_std:.2f})"
            )

    with Image.open(rough_p) as im_r:
        if im_r.size != (TEXTURE_SIZE, TEXTURE_SIZE) or im_r.mode != "RGB":
            raise RuntimeError(f"{spec.id} roughness invalid: {im_r.size} {im_r.mode}")
        r_stat = ImageStat.Stat(im_r)
        r_mean = r_stat.mean[0] / 255.0
        lo, hi = spec.roughness_range
        if not (lo <= r_mean <= hi):
            raise RuntimeError(
                f"{spec.id} roughness mean {r_mean:.3f} outside expected [{lo}, {hi}]"
            )

    return {
        "albedo_mean_rgb": [round(x / 255.0, 3) for x in a_stat.mean],
        "albedo_std": round(a_std, 2),
        "normal_z_mean": round(z_mean, 1),
        "normal_xy_std": round(xy_std, 2),
        "roughness_mean": round(r_mean, 3),
    }


def generate_one(
    cli_path: Path,
    spec: MaterialSpec,
    textures_dir: Path,
    graphs_dir: Path,
) -> dict[str, Any]:
    """Generate ``.sbs`` graph and 512x512 RGB PNG maps for a single material."""
    builder_fn = GRAPH_BUILDERS[spec.id]
    graphs_dir.mkdir(parents=True, exist_ok=True)
    sbs_dst = graphs_dir / f"{spec.id}.sbs"

    with tempfile.TemporaryDirectory(prefix=f"mcraft_{spec.id}_") as tmp_raw:
        work_dir = Path(tmp_raw)
        sbs_work = work_dir / f"{spec.id}.sbs"
        graph_name = f"Esti_{spec.id}"
        subprocess.run(
            [
                str(cli_path),
                "new",
                "pbr",
                str(sbs_work),
                "--size",
                str(TEXTURE_SIZE),
                "--name",
                graph_name,
            ],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

        gb = GraphBuilder()
        builder_fn(gb)

        with MaterialCraftClient(cli_path, work_dir) as mc:
            mc.tool("package_open", {"path": sbs_work.name})
            mc.tool("command_batch", {"steps": gb.steps})
            mc.tool("package_save", {"path": sbs_work.name})
            mc.tool(
                "outputs_export",
                {
                    "dir": "export",
                    "format": "png",
                    "depth": 8,
                    "outputs": ["basecolor", "normal", "roughness"],
                },
            )

        shutil.copy2(sbs_work, sbs_dst)
        export_dir = work_dir / "export"
        out_dir = textures_dir / spec.id
        _normalize_png_to_rgb8(export_dir / f"{graph_name}_basecolor.png", out_dir / "albedo.png")
        _normalize_png_to_rgb8(export_dir / f"{graph_name}_normal.png", out_dir / "normal.png")
        _normalize_png_to_rgb8(
            export_dir / f"{graph_name}_roughness.png", out_dir / "roughness.png"
        )

    stats = _validate_material_maps(spec, textures_dir / spec.id)
    return {"id": spec.id, **stats}


def write_manifest_and_licenses(textures_dir: Path) -> None:
    """Write ``manifest.json`` and ``LICENSES.md`` under ``textures_dir``."""
    manifest = {
        "schema_version": 1,
        "generator": "MaterialCraft 0.5.0 (materialcraft-cli)",
        "normal_convention": "opengl",
        "materials": [
            {
                "id": spec.id,
                "name": spec.name,
                "category": spec.category,
                "tile_scale_m": spec.tile_scale_m,
                "tintable": spec.tintable,
                "albedo": f"{spec.id}/albedo.png",
                "normal": f"{spec.id}/normal.png",
                "roughness": f"{spec.id}/roughness.png",
                "generator": "MaterialCraft 0.5.0",
                "license": "Generated via MaterialCraft 0.5.0 SBS library",
                "description": spec.description,
            }
            for spec in MATERIAL_SPECS
        ],
    }
    (textures_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n",
        encoding="utf-8",
    )

    licenses_md = """# EstiSketch Built-In Structural PBR Textures

The 512x512 seamless PBR texture sets (`albedo.png`, `normal.png`, `roughness.png`)
in this directory were procedurally generated headlessly with **MaterialCraft 0.5.0**
(`materialcraft-cli`) via `tools/material_pipeline/generate_materials.py`, with
reproducible source graphs stored in `tools/material_pipeline/graphs/`.

- **Normal-map convention**: OpenGL tangent-space (`+Y` up).
- **Format**: 8-bit RGB PNG (`512x512`).
- **Provenance & Licensing**: Generated using MaterialCraft 0.5.0 and its bundled
  SBS procedural library nodes (`pattern_brick_generator`, `pattern_tile_generator`,
  `pattern_polygon_1`, `noise_*`, and `materials/pbr/bricks_001` / `concrete_010`),
  governed by MaterialCraft's bundled library license.
"""
    (textures_dir / "LICENSES.md").write_text(licenses_md, encoding="utf-8")


def build_contact_sheet(textures_dir: Path, out_path: Path) -> None:
    """Assemble a labeled Albedo / Normal / Roughness grid for visual QA."""
    cols = 3
    rows = len(MATERIAL_SPECS)
    thumb = 256
    pad = 10
    label_w = 180
    header_h = 34
    width = label_w + cols * (thumb + pad) + pad
    height = header_h + rows * (thumb + pad) + pad

    sheet = Image.new("RGB", (width, height), (28, 30, 34))
    draw = ImageDraw.Draw(sheet)
    for col_idx, title in enumerate(("Albedo (sRGB)", "Normal (OpenGL +Y)", "Roughness")):
        x = label_w + col_idx * (thumb + pad) + 8
        draw.text((x, 10), title, fill=(235, 238, 242))

    for row_idx, spec in enumerate(MATERIAL_SPECS):
        y = header_h + row_idx * (thumb + pad)
        draw.text((10, y + 12), spec.id, fill=(240, 240, 240))
        draw.text((10, y + 32), f"scale={spec.tile_scale_m}m", fill=(180, 185, 192))
        draw.text((10, y + 50), f"tint={spec.tintable}", fill=(180, 185, 192))
        for col_idx, fname in enumerate(("albedo.png", "normal.png", "roughness.png")):
            p = textures_dir / spec.id / fname
            if not p.is_file():
                continue
            with Image.open(p) as im:
                tile = im.resize((thumb, thumb), Image.Resampling.BILINEAR)
                x = label_w + col_idx * (thumb + pad)
                sheet.paste(tile, (x, y))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, format="PNG", optimize=True)


def total_directory_bytes(root: Path) -> int:
    """Return recursive file byte count under ``root``."""
    return sum(p.stat().st_size for p in root.rglob("*") if p.is_file())


def main() -> None:
    """CLI entry point for generating bundled structural PBR textures."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", default=None, help="Path to materialcraft-cli binary")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_TEXTURES_DIR,
        help="Target directory for exported texture folders",
    )
    parser.add_argument(
        "--graphs-dir",
        type=Path,
        default=DEFAULT_GRAPHS_DIR,
        help="Target directory for reproducible .sbs source graphs",
    )
    parser.add_argument(
        "--materials",
        nargs="*",
        default=None,
        help="Optional subset of material IDs to regenerate",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=4,
        help="Parallel materialcraft-cli worker processes (default: 4)",
    )
    parser.add_argument(
        "--contact-sheet",
        type=Path,
        default=None,
        help="Optional path to save an albedo/normal/roughness contact sheet PNG",
    )
    args = parser.parse_args()

    cli_path = _find_cli(args.cli)
    selected_ids = set(args.materials) if args.materials else {s.id for s in MATERIAL_SPECS}
    unknown = sorted(selected_ids - set(GRAPH_BUILDERS))
    if unknown:
        raise ValueError(f"Unknown material IDs: {', '.join(unknown)}")
    specs = [s for s in MATERIAL_SPECS if s.id in selected_ids]

    args.output_dir.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []
    workers = max(1, min(args.workers, len(specs)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {
            pool.submit(generate_one, cli_path, spec, args.output_dir, args.graphs_dir): spec.id
            for spec in specs
        }
        for fut in as_completed(futs):
            res = fut.result()
            results.append(res)
            print(
                f"[ok] {res['id']:13s} | albedo={res['albedo_mean_rgb']} "
                f"nZ={res['normal_z_mean']} rough={res['roughness_mean']}"
            )

    write_manifest_and_licenses(args.output_dir)
    if args.contact_sheet is not None:
        build_contact_sheet(args.output_dir, args.contact_sheet)

    total_bytes = total_directory_bytes(args.output_dir)
    total_mb = total_bytes / (1024.0 * 1024.0)
    print(f"Total texture bundle size: {total_mb:.2f} MB ({total_bytes} bytes)")
    if math.isfinite(total_mb) and total_bytes > MAX_TOTAL_BYTES:
        print(f"WARNING: texture bundle exceeds {MAX_TOTAL_BYTES / (1024 * 1024):.1f} MB budget")


if __name__ == "__main__":
    main()
