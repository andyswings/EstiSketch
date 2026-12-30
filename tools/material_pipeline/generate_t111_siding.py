"""Generate seamless 512x512 T-111 vertical grooved siding PBR maps for EstiSketch.

Builds toroidally tileable ``albedo.png``, ``normal.png`` (OpenGL ``+Y`` up), and
``roughness.png`` (8-bit RGB) under ``src/EstiSketch/textures/t111_siding/`` using
deterministic seeded NumPy synthesis and Pillow.

Geometry models a 48" (1.22 m) T-111 structural plywood siding panel with 6 vertical
grooves at 8" OC (3/8" wide channels with chamfered shoulders and recessed crevice AO),
paired with vertical rough-sawn plywood grain and subtle panel-band tonal variation.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT_DIR = REPO_ROOT / "src" / "EstiSketch" / "textures" / "t111_siding"
TEX_SIZE = 512


def _groove_profile(
    u: np.ndarray,
    center: float,
    half_bot: float,
    half_top: float,
) -> tuple[np.ndarray, np.ndarray]:
    """Return ``(depth, slope_x)`` for one recessed vertical groove centered at ``center``."""
    # Signed wrapped distance across [0, 1) cycle
    du = np.mod(u - center + 0.5, 1.0) - 0.5
    ad = np.abs(du)

    depth = np.zeros_like(u, dtype=np.float32)
    slope_x = np.zeros_like(u, dtype=np.float32)

    flat_bot = ad <= half_bot
    chamfer = (ad > half_bot) & (ad < half_top)
    depth[flat_bot] = 1.0

    chamfer_w = max(half_top - half_bot, 1e-5)
    depth[chamfer] = 1.0 - (ad[chamfer] - half_bot) / chamfer_w
    # Going left-to-right: left wall slopes down (-), right wall slopes up (+).
    slope_x[chamfer] = np.sign(du[chamfer]).astype(np.float32)
    return depth, slope_x


def _periodic_vertical_grain(
    size: int,
    rng: np.random.Generator,
) -> tuple[np.ndarray, np.ndarray]:
    """Synthesize seamless vertical rough-sawn plywood grain in ``[0..size, 0..size]``."""
    y = np.linspace(0.0, 2.0 * np.pi, size, endpoint=False, dtype=np.float32)[:, None]
    x = np.linspace(0.0, 2.0 * np.pi, size, endpoint=False, dtype=np.float32)[None, :]

    # Long vertical fiber streaks (high X frequency, low Y frequency for toroidal tiling)
    grain = np.zeros((size, size), dtype=np.float32)
    for x_freq, y_freq, amp in (
        (18, 1, 0.24),
        (36, 2, 0.22),
        (64, 3, 0.18),
        (96, 4, 0.14),
        (144, 6, 0.10),
    ):
        phase_x = float(rng.uniform(0.0, 2.0 * np.pi))
        phase_y = float(rng.uniform(0.0, 2.0 * np.pi))
        wobble = 0.35 * np.sin(y_freq * y + phase_y)
        grain += amp * np.sin(x_freq * x + wobble + phase_x)

    # Fine vertical saw-kerf fiber noise smoothed along Y so tiling wraps cleanly
    fine_x = rng.normal(0.0, 0.055, size=(1, size)).astype(np.float32)
    fine_xy = rng.normal(0.0, 0.032, size=(size, size)).astype(np.float32)
    # 5-tap periodic vertical blur on fine_xy to emphasize vertical rough-sawn texture
    fine_vert = sum(
        w * np.roll(fine_xy, shift, axis=0)
        for shift, w in ((-2, 1.0), (-1, 2.0), (0, 3.0), (1, 2.0), (2, 1.0))
    ) / 9.0

    # Faint horizontal rotary-peel cathedral variation (subtle, keeps grain dominant vertical)
    cathedral = 0.05 * np.sin(2.0 * y + 0.6 * np.sin(6.0 * x + 1.1))
    combined = grain * 0.075 + fine_x + fine_vert + cathedral * 0.25

    # Horizontal micro-height field for grain normal contribution
    grain_x_slope = (np.roll(combined, -1, axis=1) - np.roll(combined, 1, axis=1)) * 1.4
    grain_y_slope = (np.roll(combined, -1, axis=0) - np.roll(combined, 1, axis=0)) * 0.45
    return combined, np.stack([grain_x_slope, grain_y_slope], axis=0)


def generate_t111_siding_maps(size: int = TEX_SIZE, seed: int = 1110) -> tuple[Image.Image, ...]:
    """Synthesize seamless ``(albedo, normal, roughness)`` RGB Pillow images for T-111."""
    rng = np.random.default_rng(seed)
    n_grooves = 6  # 48" panel / 8" OC = 6 vertical channels
    xs = np.linspace(0.0, float(n_grooves), size, endpoint=False, dtype=np.float32)
    band_idx = np.floor(xs).astype(np.int32)
    u = np.mod(xs, 1.0)

    # 3/8" groove across 8" spacing ~= 0.047 of cycle; chamfered shoulders to ~0.078
    groove_depth_1d, groove_slope_1d = _groove_profile(
        u, center=0.5, half_bot=0.022, half_top=0.044
    )

    # Soft crevice ambient occlusion hugging the groove walls
    du = np.abs(np.mod(u - 0.5 + 0.5, 1.0) - 0.5)
    crevice_ao_1d = np.exp(-0.5 * (du / 0.048) ** 2).astype(np.float32)

    # Subtle per-strip tonal shift mimicking rough-sawn veneer variations between grooves
    band_shifts = rng.uniform(-0.028, 0.028, size=n_grooves).astype(np.float32)
    band_tone_1d = band_shifts[band_idx]

    grain, grain_slopes = _periodic_vertical_grain(size, rng)

    # Base tintable grayscale albedo: plywood face ~0.88, chamfer ~0.60, groove floor ~0.32
    albedo_1d = np.full(size, 0.88, dtype=np.float32) + band_tone_1d
    albedo_1d -= crevice_ao_1d * 0.28
    albedo_1d -= groove_depth_1d * 0.30
    # Slight directional shading across left/right groove shoulders for depth readability
    du_signed = np.mod(u - 0.5 + 0.5, 1.0) - 0.5
    left_wall = (du_signed < -0.018) & (du_signed > -0.052)
    right_wall = (du_signed > 0.018) & (du_signed < 0.052)
    albedo_1d[left_wall] -= 0.06
    albedo_1d[right_wall] += 0.03

    albedo = np.clip(albedo_1d[None, :] + grain, 0.16, 1.0)
    albedo_u8 = np.repeat((albedo * 255.0).round().astype(np.uint8)[:, :, None], 3, axis=2)

    # OpenGL (+Y up) tangent-space normal map: strong vertical groove walls + fine wood relief
    sx = -groove_slope_1d[None, :] * 0.82 - grain_slopes[0] * 0.38
    sy = -grain_slopes[1] * 0.25
    sz = np.sqrt(np.maximum(1.0 - np.clip(sx * sx + sy * sy, 0.0, 0.90), 0.10))
    inv_len = 1.0 / np.sqrt(sx * sx + sy * sy + sz * sz)
    normal_rgb = np.stack(
        [
            np.clip((sx * inv_len * 0.5 + 0.5) * 255.0, 0.0, 255.0),
            np.clip((sy * inv_len * 0.5 + 0.5) * 255.0, 0.0, 255.0),
            np.clip((sz * inv_len * 0.5 + 0.5) * 255.0, 0.0, 255.0),
        ],
        axis=2,
    ).round().astype(np.uint8)

    # Matte rough-sawn plywood face (~0.80), grooves slightly rougher (~0.92)
    rough_1d = 0.80 + groove_depth_1d * 0.12 + crevice_ao_1d * 0.04
    rough = np.clip(rough_1d[None, :] - grain * 0.45, 0.68, 0.96)
    rough_u8 = np.repeat((rough * 255.0).round().astype(np.uint8)[:, :, None], 3, axis=2)

    return (
        Image.fromarray(albedo_u8, mode="RGB"),
        Image.fromarray(normal_rgb, mode="RGB"),
        Image.fromarray(rough_u8, mode="RGB"),
    )


def main() -> None:
    """Write T-111 vertical grooved siding PBR textures into ``--out-dir``."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--size", type=int, default=TEX_SIZE)
    args = parser.parse_args()

    out_dir: Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    albedo_img, normal_img, rough_img = generate_t111_siding_maps(size=args.size)
    albedo_img.save(out_dir / "albedo.png")
    normal_img.save(out_dir / "normal.png")
    rough_img.save(out_dir / "roughness.png")
    print(f"Generated t111_siding PBR maps ({args.size}x{args.size}) -> {out_dir}")


if __name__ == "__main__":
    main()
