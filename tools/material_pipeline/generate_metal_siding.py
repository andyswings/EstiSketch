"""Generate seamless 512x512 ribbed metal siding PBR maps for EstiSketch.

Builds toroidally tileable ``albedo.png``, ``normal.png`` (OpenGL ``+Y`` up), and
``roughness.png`` (8-bit RGB) under ``src/EstiSketch/textures/metal_siding/`` using
deterministic seeded NumPy synthesis and Pillow.

Geometry models a 36" agricultural/post-frame ribbed steel panel (``tile_scale_m = 0.92``)
with 4 major trapezoidal ribs at 9" OC and 2 minor anti-oil-canning striation ribs per cycle.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT_DIR = REPO_ROOT / "src" / "EstiSketch" / "textures" / "metal_siding"
TEX_SIZE = 512


def _trapezoid_profile(
    u: np.ndarray,
    foot_l: float,
    crown_l: float,
    crown_r: float,
    foot_r: float,
    peak: float,
) -> tuple[np.ndarray, np.ndarray]:
    """Return `(height, slope)` for one trapezoidal rib across normalized cycle `u`."""
    h = np.zeros_like(u, dtype=np.float32)
    dh = np.zeros_like(u, dtype=np.float32)

    rise_mask = (u >= foot_l) & (u < crown_l)
    top_mask = (u >= crown_l) & (u <= crown_r)
    fall_mask = (u > crown_r) & (u <= foot_r)

    rise_w = max(crown_l - foot_l, 1e-5)
    fall_w = max(foot_r - crown_r, 1e-5)

    h[rise_mask] = peak * (u[rise_mask] - foot_l) / rise_w
    dh[rise_mask] = 1.0

    h[top_mask] = peak

    h[fall_mask] = peak * (foot_r - u[fall_mask]) / fall_w
    dh[fall_mask] = -1.0
    return h, dh


def _rib_cycle_fields(size: int, ribs: int = 4) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Build `(u, height, slope_x)` arrays for `ribs` seamless cycles across `size` pixels."""
    xs = np.linspace(0.0, float(ribs), size, endpoint=False, dtype=np.float32)
    u = np.mod(xs, 1.0)

    # Major trapezoidal rib centered at u = 0.14 (flanks 0.03..0.10 and 0.18..0.25)
    maj_h, maj_dir = _trapezoid_profile(u, 0.03, 0.10, 0.18, 0.25, peak=1.0)

    # Two minor anti-oil-canning striation ribs centered at u = 0.49 and u = 0.75 (width 0.08)
    min1_h, min1_dir = _trapezoid_profile(u, 0.45, 0.475, 0.505, 0.53, peak=0.26)
    min2_h, min2_dir = _trapezoid_profile(u, 0.71, 0.735, 0.765, 0.79, peak=0.26)

    height = np.maximum(maj_h, np.maximum(min1_h, min2_h))
    slope_x = maj_dir * 0.85 + (min1_dir + min2_dir) * 0.40
    return u, height, slope_x


def _gaussian_foot(u: np.ndarray, center: float, sigma: float) -> np.ndarray:
    """Periodic Gaussian crevice mask around normalized rib foot `center`."""
    d = np.abs(np.mod(u - center + 0.5, 1.0) - 0.5)
    return np.exp(-0.5 * (d / sigma) ** 2).astype(np.float32)


def generate_metal_siding_maps(size: int = TEX_SIZE, seed: int = 2026) -> tuple[Image.Image, ...]:
    """Synthesize seamless `(albedo, normal, roughness)` RGB Pillow images."""
    rng = np.random.default_rng(seed)
    u_1d, h_1d, sx_1d = _rib_cycle_fields(size, ribs=4)

    # Baked crevice AO along both feet of each major rib and minor striation ribs.
    maj_crevice = np.maximum(
        _gaussian_foot(u_1d, 0.025, 0.018),
        _gaussian_foot(u_1d, 0.255, 0.018),
    )
    min_crevice = np.maximum.reduce(
        [
            _gaussian_foot(u_1d, 0.448, 0.012),
            _gaussian_foot(u_1d, 0.532, 0.012),
            _gaussian_foot(u_1d, 0.708, 0.012),
            _gaussian_foot(u_1d, 0.792, 0.012),
        ]
    )

    # Base tintable grayscale albedo: flat pan 0.86, crevices down to 0.52, crowns up to 1.00.
    albedo_1d = np.full(size, 0.86, dtype=np.float32)
    albedo_1d -= maj_crevice * 0.34
    albedo_1d -= min_crevice * 0.10

    left_maj_flank = (u_1d >= 0.03) & (u_1d < 0.10)
    top_maj_crown = (u_1d >= 0.10) & (u_1d <= 0.18)
    right_maj_flank = (u_1d > 0.18) & (u_1d <= 0.25)
    albedo_1d[left_maj_flank] = 0.94
    albedo_1d[top_maj_crown] = 1.00
    albedo_1d[right_maj_flank] = 0.70

    # Minor rib subtle crown lift & directional contrast
    for fc, cl, cr, fr in ((0.45, 0.475, 0.505, 0.53), (0.71, 0.735, 0.765, 0.79)):
        albedo_1d[(u_1d >= fc) & (u_1d < cl)] = 0.92
        albedo_1d[(u_1d >= cl) & (u_1d <= cr)] = 0.95
        albedo_1d[(u_1d > cr) & (u_1d <= fr)] = 0.79

    # Tile along Y with fine brushed vertical micro-grain (±0.015).
    grain_x = rng.normal(0.0, 0.008, size=(1, size)).astype(np.float32)
    grain_xy = rng.normal(0.0, 0.005, size=(size, size)).astype(np.float32)
    albedo = np.clip(albedo_1d[None, :] + grain_x + grain_xy, 0.0, 1.0)
    albedo_u8 = np.repeat((albedo * 255.0).round().astype(np.uint8)[:, :, None], 3, axis=2)

    # OpenGL (+Y up) tangent-space normal map from analytical rib slope.
    # Flat pan has (0, 0, 1) -> (128, 128, 255); major flanks tilt sharply left/right.
    nx_1d = -sx_1d
    ny_1d = np.zeros_like(nx_1d)
    nz_1d = np.sqrt(np.maximum(1.0 - np.clip(nx_1d * nx_1d, 0.0, 0.92), 0.08))
    inv_len = 1.0 / np.sqrt(nx_1d * nx_1d + ny_1d * ny_1d + nz_1d * nz_1d)
    nx = np.broadcast_to((nx_1d * inv_len)[None, :], (size, size))
    ny = np.broadcast_to((ny_1d * inv_len)[None, :], (size, size))
    nz = np.broadcast_to((nz_1d * inv_len)[None, :], (size, size))
    normal_rgb = np.stack(
        [
            np.clip((nx * 0.5 + 0.5) * 255.0, 0.0, 255.0),
            np.clip((ny * 0.5 + 0.5) * 255.0, 0.0, 255.0),
            np.clip((nz * 0.5 + 0.5) * 255.0, 0.0, 255.0),
        ],
        axis=2,
    ).round().astype(np.uint8)

    # Roughness: pan 0.38, major crowns/flanks 0.24 (sharp sheen), crevices 0.56.
    rough_1d = np.full(size, 0.38, dtype=np.float32)
    rough_1d[h_1d > 0.4] = 0.24
    rough_1d = np.where(maj_crevice > 0.25, np.maximum(rough_1d, 0.38 + maj_crevice * 0.18), rough_1d)
    rough_1d = np.where(min_crevice > 0.35, np.maximum(rough_1d, 0.38 + min_crevice * 0.08), rough_1d)
    rough = np.clip(rough_1d[None, :] + grain_x * 0.6 + grain_xy * 0.3, 0.12, 0.90)
    rough_u8 = np.repeat((rough * 255.0).round().astype(np.uint8)[:, :, None], 3, axis=2)

    return (
        Image.fromarray(albedo_u8, mode="RGB"),
        Image.fromarray(normal_rgb, mode="RGB"),
        Image.fromarray(rough_u8, mode="RGB"),
    )


def main() -> None:
    """Write ribbed metal siding PBR textures into ``--out-dir``."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--size", type=int, default=TEX_SIZE)
    args = parser.parse_args()

    out_dir: Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    albedo_img, normal_img, rough_img = generate_metal_siding_maps(size=args.size)
    albedo_img.save(out_dir / "albedo.png")
    normal_img.save(out_dir / "normal.png")
    rough_img.save(out_dir / "roughness.png")
    print(f"Generated metal_siding PBR maps ({args.size}x{args.size}) -> {out_dir}")


if __name__ == "__main__":
    main()
