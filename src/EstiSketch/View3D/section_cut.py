"""Pure-Python math and state serialization for vertical & angled 3D section cuts.

World coordinates are right-handed Z-up **meters**. The plane normal points toward
the **clipped (hidden)** half-space: points ``p`` with ``dot(normal, p) - offset_m > 0``
are cut away. Contains zero GTK/Cairo imports.
"""

from __future__ import annotations

from dataclasses import dataclass
import math

Vec3 = tuple[float, float, float]


def _dot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _sub(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _add(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _scale(a: Vec3, s: float) -> Vec3:
    return (a[0] * s, a[1] * s, a[2] * s)


def _cross(a: Vec3, b: Vec3) -> Vec3:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _normalize(v: Vec3) -> Vec3:
    length = math.sqrt(_dot(v, v))
    if length < 1e-9 or not math.isfinite(length):
        return (1.0, 0.0, 0.0)
    return (v[0] / length, v[1] / length, v[2] / length)


@dataclass
class SectionCutState:
    """State of the interactive vertical or angled 3D section cutting plane.

    Attributes:
        enabled: Whether the cutting plane is currently active.
        preset: Axis preset (``"x"``, ``"y"``, or ``"custom"``).
        azimuth_deg: Horizontal orientation angle around Z in **degrees** (`0..360`).
        tilt_deg: Vertical tilt angle in **degrees** (`-85..85`, `0` = vertical cut).
        offset_m: Signed plane offset along ``normal_vector()`` in **meters**.
        flipped: Negates the normal to cut away the opposite side.
        show_plane: Whether to draw the translucent cut guide & drag handle overlay.
    """

    enabled: bool = False
    preset: str = "x"
    azimuth_deg: float = 0.0
    tilt_deg: float = 0.0
    offset_m: float = 0.0
    flipped: bool = False
    show_plane: bool = True

    def normal_vector(self) -> Vec3:
        """Return the unit normal vector pointing toward the clipped half-space (Z-up)."""
        az = math.radians(self.azimuth_deg)
        tilt = math.radians(max(-85.0, min(85.0, self.tilt_deg)))
        cos_t = math.cos(tilt)
        nx = cos_t * math.cos(az)
        ny = cos_t * math.sin(az)
        nz = math.sin(tilt)
        if self.flipped:
            nx, ny, nz = -nx, -ny, -nz
        return _normalize((nx, ny, nz))

    def to_dict(self) -> dict[str, object]:
        """Serialize this section cut state into a JSON-friendly dictionary."""
        return {
            "enabled": bool(self.enabled),
            "preset": str(self.preset or "x"),
            "azimuth_deg": float(self.azimuth_deg) % 360.0,
            "tilt_deg": max(-85.0, min(85.0, float(self.tilt_deg))),
            "offset_m": float(self.offset_m),
            "flipped": bool(self.flipped),
            "show_plane": bool(self.show_plane),
        }

    @classmethod
    def from_dict(cls, raw: object) -> SectionCutState:
        """Deserialize a ``SectionCutState`` from a dictionary, ignoring invalid fields."""
        if not isinstance(raw, dict):
            return cls()
        preset = str(raw.get("preset") or "x").strip().lower()
        if preset not in ("x", "y", "custom"):
            preset = "x"
        az = raw.get("azimuth_deg", 0.0)
        tilt = raw.get("tilt_deg", 0.0)
        offset = raw.get("offset_m", 0.0)
        return cls(
            enabled=bool(raw.get("enabled", False)),
            preset=preset,
            azimuth_deg=float(az) % 360.0 if isinstance(az, (int, float)) else 0.0,
            tilt_deg=max(-85.0, min(85.0, float(tilt))) if isinstance(tilt, (int, float)) else 0.0,
            offset_m=float(offset) if isinstance(offset, (int, float)) else 0.0,
            flipped=bool(raw.get("flipped", False)),
            show_plane=bool(raw.get("show_plane", True)),
        )


def bounds_offset_range(
    normal: Vec3,
    bounds_min: Vec3,
    bounds_max: Vec3,
    *,
    padding_m: float = 0.25,
) -> tuple[float, float]:
    """Return ``(min_offset_m, max_offset_m)`` covering all 8 AABB corners along ``normal``."""
    n = _normalize(normal)
    xs = (bounds_min[0], bounds_max[0])
    ys = (bounds_min[1], bounds_max[1])
    zs = (bounds_min[2], bounds_max[2])
    projs = [
        _dot(n, (x, y, z))
        for x in xs
        for y in ys
        for z in zs
    ]
    pad = max(0.0, float(padding_m))
    return (min(projs) - pad, max(projs) + pad)


def section_plane_quad_and_handle(
    state: SectionCutState,
    bounds_min: Vec3,
    bounds_max: Vec3,
    *,
    margin_m: float = 0.35,
    handle_length_m: float = 0.85,
) -> tuple[list[Vec3], Vec3, Vec3]:
    """Compute world-space section guide quad corners, center, and drag-handle tip.

    Args:
        state: Active section cut parameters.
        bounds_min: Scene AABB minimum corner in Z-up **meters**.
        bounds_max: Scene AABB maximum corner in Z-up **meters**.
        margin_m: Extra margin framing the cut quad beyond scene extents in **meters**.
        handle_length_m: Length of the normal drag-handle arrow in **meters**.

    Returns:
        Tuple ``(quad_corners, center, handle_tip)`` in Z-up world **meters**.
    """
    n = state.normal_vector()
    ref: Vec3 = (0.0, 0.0, 1.0) if abs(n[2]) < 0.9 else (1.0, 0.0, 0.0)
    u = _normalize(_cross(ref, n))
    v = _normalize(_cross(n, u))

    b_center: Vec3 = (
        0.5 * (bounds_min[0] + bounds_max[0]),
        0.5 * (bounds_min[1] + bounds_max[1]),
        0.5 * (bounds_min[2] + bounds_max[2]),
    )
    half_ext: Vec3 = (
        max(0.5, 0.5 * (bounds_max[0] - bounds_min[0])),
        max(0.5, 0.5 * (bounds_max[1] - bounds_min[1])),
        max(0.5, 0.5 * (bounds_max[2] - bounds_min[2])),
    )
    hu = sum(abs(u[i]) * half_ext[i] for i in range(3)) + margin_m
    hv = sum(abs(v[i]) * half_ext[i] for i in range(3)) + margin_m

    center_dist = _dot(n, b_center)
    center = _add(b_center, _scale(n, state.offset_m - center_dist))
    corners = [
        _add(_add(center, _scale(u, -hu)), _scale(v, -hv)),
        _add(_add(center, _scale(u, hu)), _scale(v, -hv)),
        _add(_add(center, _scale(u, hu)), _scale(v, hv)),
        _add(_add(center, _scale(u, -hu)), _scale(v, hv)),
    ]
    handle_tip = _add(center, _scale(n, handle_length_m))
    return (corners, center, handle_tip)


def ray_drag_offset_m(
    ray_origin: Vec3,
    ray_dir: Vec3,
    axis_origin: Vec3,
    axis_normal: Vec3,
) -> float | None:
    """Return the signed section plane ``offset_m`` closest to a 3D screen ray.

    Solves the closest point on the axis line ``axis_origin + s * axis_normal`` to
    the ray ``ray_origin + t * ray_dir``, returning ``dot(axis_normal, point)``.
    Returns ``None`` if the ray is nearly parallel to the axis normal.
    """
    n = _normalize(axis_normal)
    d = _normalize(ray_dir)
    w0 = _sub(axis_origin, ray_origin)
    b = _dot(n, d)
    denom = 1.0 - b * b
    if denom < 1e-4:
        return None
    dn = _dot(n, w0)
    dd = _dot(d, w0)
    s = (b * dd - dn) / denom
    if not math.isfinite(s):
        return None
    return _dot(n, axis_origin) + s
