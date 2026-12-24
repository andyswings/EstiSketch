"""Generate seamless 512x512 residential lawn grass PBR maps for EstiSketch.

Builds toroidally tileable ``albedo.png``, ``normal.png`` (OpenGL ``+Y`` up), and
``roughness.png`` (8-bit RGB) under ``src/EstiSketch/textures/grass/`` using
deterministic seeded NumPy synthesis and Pillow.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT_DIR = REPO_ROOT / "src" / "EstiSketch" / "textures" / "grass"
TEX_SIZE = 512


def _periodic_value_noise(
    size: int,
    cells: int,
    rng: np.random.Generator,
) -> np.ndarray:
    """Return a toroidally seamless `[0, 1]` 2D value-noise field of `(size, size)`."""
    grid = rng.random((cells, cells), dtype=np.float32)
    coords = np.linspace(0.0, float(cells), size, endpoint=False, dtype=np.float32)
    gx, gy = np.meshgrid(coords, coords)
    x0 = np.floor(gx).astype(np.int32) % cells
    y0 = np.floor(gy).astype(np.int32) % cells
    x1 = (x0 + 1) % cells
    y1 = (y0 + 1) % cells
    tx = gx - np.floor(gx)
    ty = gy - np.floor(gy)
    ux = tx * tx * (3.0 - 2.0 * tx)
    uy = ty * ty * (3.0 - 2.0 * ty)

    v00 = grid[y0, x0]
    v10 = grid[y0, x1]
    v01 = grid[y1, x0]
    v11 = grid[y1, x1]
    top = v00 * (1.0 - ux) + v10 * ux
    bot = v01 * (1.0 - ux) + v11 * ux
    return top * (1.0 - uy) + bot * uy


def _periodic_fbm(
    size: int,
    base_cells: int,
    octaves: int,
    rng: np.random.Generator,
) -> np.ndarray:
    """Compute a normalized `[0, 1]` periodic fBm field over integer-octave frequencies."""
    accum = np.zeros((size, size), dtype=np.float32)
    amp = 0.5
    total_amp = 0.0
    cells = base_cells
    for _ in range(octaves):
        accum += amp * _periodic_value_noise(size, min(cells, size), rng)
        total_amp += amp
        amp *= 0.5
        cells *= 2
    return accum / max(total_amp, 1e-6)


def _paint_wrapped_blades(
    size: int,
    count: int,
    rng: np.random.Generator,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Synthesize wrapped grass blades returning `(height, blade_tint, ao_mask)`."""
    height = np.zeros((size, size), dtype=np.float32)
    tint = np.zeros((size, size), dtype=np.float32)
    weight = np.zeros((size, size), dtype=np.float32)

    cx = rng.uniform(0.0, float(size), size=count)
    cy = rng.uniform(0.0, float(size), size=count)
    angles = rng.uniform(0.0, 2.0 * np.pi, size=count)
    lengths = rng.uniform(7.0, 17.0, size=count)
    widths = rng.uniform(1.0, 2.1, size=count)
    curvatures = rng.uniform(-0.28, 0.28, size=count)
    blade_vals = rng.uniform(0.25, 1.0, size=count)
    blade_heights = rng.uniform(0.45, 1.0, size=count)

    steps = 11
    t_vals = np.linspace(0.0, 1.0, steps, dtype=np.float32)
    # Taper width toward blade tip while giving a subtle arch in height.
    taper = 1.0 - 0.72 * (t_vals ** 1.35)
    profile_h = np.sin(t_vals * np.pi * 0.85) * 0.85 + 0.15

    yy, xx = np.mgrid[-2:3, -2:3]
    offsets = np.stack([xx.ravel(), yy.ravel()], axis=1)

    for i in range(count):
        ang = float(angles[i])
        dx = np.cos(ang)
        dy = np.sin(ang)
        nx = -dy
        ny = dx
        length = float(lengths[i])
        bend = float(curvatures[i]) * length
        bh = float(blade_heights[i])
        bv = float(blade_vals[i])
        bw = float(widths[i])

        for s in range(steps):
            t = float(t_vals[s])
            lat = bend * (t * t)
            px = cx[i] + dx * (t * length) + nx * lat
            py = cy[i] + dy * (t * length) + ny * lat
            r = max(0.65, bw * float(taper[s]))
            h_val = bh * float(profile_h[s])

            ix0 = int(np.floor(px))
            iy0 = int(np.floor(py))
            for ox, oy in offsets:
                dist2 = (float(ix0 + ox) - px) ** 2 + (float(iy0 + oy) - py) ** 2
                if dist2 > (r + 0.8) ** 2:
                    continue
                falloff = float(np.exp(-dist2 / (0.65 * r * r)))
                gx = (ix0 + int(ox)) % size
                gy = (iy0 + int(oy)) % size
                h_sample = h_val * falloff
                if h_sample > height[gy, gx]:
                    height[gy, gx] = h_sample
                tint[gy, gx] += bv * falloff
                weight[gy, gx] += falloff

    norm_tint = np.where(weight > 1e-4, tint / np.maximum(weight, 1e-4), 0.5)
    ao_mask = np.clip(0.55 + 0.45 * height, 0.40, 1.0)
    return height, norm_tint, ao_mask


def generate_grass_maps(out_dir: Path, seed: int = 20261218) -> tuple[Path, Path, Path]:
    """Generate `albedo.png`, `normal.png`, and `roughness.png` inside `out_dir`."""
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)

    macro = _periodic_fbm(TEX_SIZE, base_cells=4, octaves=4, rng=rng)
    clump = _periodic_fbm(TEX_SIZE, base_cells=12, octaves=4, rng=rng)
    micro = _periodic_fbm(TEX_SIZE, base_cells=32, octaves=3, rng=rng)
    blade_h, blade_tint, ao_mask = _paint_wrapped_blades(TEX_SIZE, count=9500, rng=rng)

    # Combine macro soil/thatch, turf clumps, and directional blades into heightfield [0, 1].
    height = np.clip(
        0.18 * macro + 0.24 * clump + 0.14 * micro + 0.44 * blade_h,
        0.0,
        1.0,
    )

    # Natural muted residential lawn palette (avoid neon greens).
    soil_thatch = np.array([86.0, 92.0, 52.0], dtype=np.float32)
    olive_turf = np.array([72.0, 102.0, 50.0], dtype=np.float32)
    fresh_meadow = np.array([92.0, 126.0, 62.0], dtype=np.float32)
    warm_tip = np.array([108.0, 128.0, 66.0], dtype=np.float32)

    thatch_mix = np.clip((0.55 - clump) * 1.45, 0.0, 0.55)[..., None]
    blade_mix = np.clip(0.30 + 0.70 * blade_tint, 0.0, 1.0)[..., None]
    tip_mix = np.clip((blade_h - 0.52) * 1.6, 0.0, 0.45)[..., None]

    base_col = olive_turf * (1.0 - blade_mix) + fresh_meadow * blade_mix
    base_col = base_col * (1.0 - thatch_mix) + soil_thatch * thatch_mix
    base_col = base_col * (1.0 - tip_mix) + warm_tip * tip_mix

    # Subtle macro mottling + crevice AO.
    macro_gain = (0.88 + 0.24 * macro)[..., None]
    micro_gain = (0.93 + 0.14 * micro)[..., None]
    albedo_f = np.clip(base_col * macro_gain * micro_gain * ao_mask[..., None], 0.0, 255.0)
    albedo_u8 = albedo_f.astype(np.uint8)

    # Periodic central-difference Sobel gradient for OpenGL (+Y up) tangent-space normal map.
    # Note: image row y=0 is top (+V), so image +Y downward corresponds to -V in OpenGL.
    # Therefore dH/dv = -(H(y+1) - H(y-1)) = H(y-1) - H(y+1).
    h_xp = np.roll(height, -1, axis=1)
    h_xm = np.roll(height, 1, axis=1)
    h_yp = np.roll(height, -1, axis=0)
    h_ym = np.roll(height, 1, axis=0)
    strength = 1.65
    dx = (h_xp - h_xm) * 0.5 * strength
    dy = (h_ym - h_yp) * 0.5 * strength
    nx = -dx
    ny = -dy
    nz = np.ones_like(height)
    inv_len = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-8)
    normal_f = np.stack([nx * inv_len, ny * inv_len, nz * inv_len], axis=-1)
    normal_u8 = np.clip((normal_f * 0.5 + 0.5) * 255.0, 0.0, 255.0).astype(np.uint8)

    # Matte grass roughness in 0.78..0.95 (blade tips slightly smoother, thatch/crevices rougher).
    rough_val = np.clip(0.94 - 0.13 * blade_h + 0.03 * (1.0 - clump) - 0.02 * micro, 0.78, 0.96)
    rough_gray = np.clip(rough_val * 255.0, 0.0, 255.0).astype(np.uint8)
    rough_u8 = np.repeat(rough_gray[..., None], 3, axis=-1)

    albedo_path = out_dir / "albedo.png"
    normal_path = out_dir / "normal.png"
    roughness_path = out_dir / "roughness.png"
    Image.fromarray(albedo_u8, mode="RGB").save(albedo_path, format="PNG", optimize=True)
    Image.fromarray(normal_u8, mode="RGB").save(normal_path, format="PNG", optimize=True)
    Image.fromarray(rough_u8, mode="RGB").save(roughness_path, format="PNG", optimize=True)
    return albedo_path, normal_path, roughness_path


def main() -> None:
    """CLI entrypoint for generating built-in seamless grass PBR maps."""
    parser = argparse.ArgumentParser(description="Generate seamless 512x512 grass PBR maps.")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--seed", type=int, default=20261218)
    args = parser.parse_args()
    paths = generate_grass_maps(args.out_dir, seed=args.seed)
    for path in paths:
        print(f"Wrote {path} ({path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
