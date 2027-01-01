"""Optional Python wrapper around the native Rust ``EstiSketch._native_3d`` extension.

The main EstiSketch 2D application and headless test suite continue to operate if
the compiled Rust extension is unavailable in a checkout; availability can be
queried via :func:`is_native_3d_available`.
"""

from __future__ import annotations

from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import importlib
import json
import os
from pathlib import Path
import struct
import sys
import threading
from typing import Any, Protocol, TypedDict, cast
import warnings
import zlib

from .scene_ir import SceneDeltaIR, SceneIR


@dataclass(frozen=True)
class AssetMaterialSlotInfo:
    """Material slot discovered on a `.glb`, `.gltf`, or `.obj`/`.mtl` mesh."""

    name: str
    base_color_srgb: tuple[float, float, float, float]
    roughness: float
    metallic: float
    style: str
    albedo_texture: str | None = None


@dataclass(frozen=True)
class AssetInspection:
    """Geometry summary returned by Rust `.glb`/`.gltf`/`.obj` asset inspection.

    Attributes:
        size_m: Normalized bounding extents ``(width, depth, height)`` in **meters**.
        silhouette_2d_m: Counter-clockwise 2D convex hull polygon in **meters**.
        mesh_hash: Deterministic 64-bit hex hash over vertex geometry.
        triangle_count: Total decoded triangles across all primitives.
        material_slots: Discovered PBR material slots on the mesh.
        symbol_2d_outer: Normalized ``[-0.5, 0.5]`` 2D footprint polygon (Y-down plan).
        symbol_2d_creases: Normalized ``[-0.5, 0.5]`` 2D projected interior crease lines.
    """

    size_m: tuple[float, float, float]
    silhouette_2d_m: list[tuple[float, float]]
    mesh_hash: str
    triangle_count: int
    material_slots: list[AssetMaterialSlotInfo] = ()  # type: ignore[assignment]
    symbol_2d_outer: list[tuple[float, float]] = ()  # type: ignore[assignment]
    symbol_2d_creases: list[tuple[tuple[float, float], tuple[float, float]]] = ()  # type: ignore[assignment]


@dataclass(frozen=True)
class PickHit:
    """Closest raycast intersection returned by the Rust 3D BVH picker.

    Attributes:
        entity_id: Source ``SceneIR`` entity identifier.
        entity_kind: Entity category (``"wall"``, ``"opening"``, ``"room"``, ``"roof"``,
            ``"stair"``, ``"fixture"``).
        sub_part: Hit mesh sub-part (``"LeftFace"``, ``"RightFace"``, ``"RoofDeck"``, etc.).
        world_pos_m: Intersection point ``(x, y, z)`` in **meters** (Z-up).
        normal: Unit surface normal facing back toward the camera ray in **meters**.
        distance_m: Distance along ray from origin in **meters**.
    """

    entity_id: str
    entity_kind: str
    sub_part: str
    world_pos_m: tuple[float, float, float]
    normal: tuple[float, float, float]
    distance_m: float


def _as_vec3(value: object, field_name: str) -> tuple[float, float, float]:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ValueError(f"PickHit.{field_name} must be a 3-element sequence")
    coords: list[float] = []
    for elem in value:
        if not isinstance(elem, (int, float)):
            raise ValueError(f"PickHit.{field_name} entries must be numeric")
        coords.append(float(elem))
    return (coords[0], coords[1], coords[2])


def parse_pick_hit(raw_json: str | None) -> PickHit | None:
    """Parse a JSON ``PickHit`` string from ``_native_3d`` into :class:`PickHit`."""
    if not raw_json:
        return None
    parsed = json.loads(raw_json)
    if not isinstance(parsed, dict):
        raise ValueError("Expected JSON object for PickHit")
    entity_id = parsed.get("entity_id")
    entity_kind = parsed.get("entity_kind")
    sub_part = parsed.get("sub_part")
    distance_m = parsed.get("distance_m")
    if not isinstance(entity_id, str) or not isinstance(entity_kind, str):
        raise ValueError("Malformed PickHit fields from native 3D picker")
    if not isinstance(sub_part, str) or not isinstance(distance_m, (int, float)):
        raise ValueError("Malformed PickHit fields from native 3D picker")
    return PickHit(
        entity_id=entity_id,
        entity_kind=entity_kind,
        sub_part=sub_part,
        world_pos_m=_as_vec3(parsed.get("world_pos_m"), "world_pos_m"),
        normal=_as_vec3(parsed.get("normal"), "normal"),
        distance_m=float(distance_m),
    )


@dataclass(frozen=True)
class RenderProgress:
    """Progress snapshot returned by :class:`PyRenderJobProtocol`."""

    width: int
    height: int
    completed_samples: int
    target_samples: int
    completed_tiles: int
    total_tiles: int
    pass_index: int
    total_passes: int
    elapsed_ms: float
    is_done: bool
    cancelled: bool
    dirty: bool
    error: str | None = None
    effective_threads: int = 1


def parse_render_progress(raw_json: str) -> RenderProgress:
    """Parse a JSON ``RenderProgress`` string from ``PyRenderJob``."""
    parsed = json.loads(raw_json)
    if not isinstance(parsed, dict):
        raise ValueError("Expected JSON object for RenderProgress")
    err_raw = parsed.get("error")
    return RenderProgress(
        width=int(parsed.get("width", 0)),
        height=int(parsed.get("height", 0)),
        completed_samples=int(parsed.get("completed_samples", 0)),
        target_samples=int(parsed.get("target_samples", 0)),
        completed_tiles=int(parsed.get("completed_tiles", 0)),
        total_tiles=int(parsed.get("total_tiles", 0)),
        pass_index=int(parsed.get("pass_index", 0)),
        total_passes=int(parsed.get("total_passes", 0)),
        elapsed_ms=float(parsed.get("elapsed_ms", 0.0)),
        is_done=bool(parsed.get("is_done", False)),
        cancelled=bool(parsed.get("cancelled", False)),
        dirty=bool(parsed.get("dirty", False)),
        error=str(err_raw) if isinstance(err_raw, str) and err_raw else None,
        effective_threads=int(parsed.get("effective_threads", 1)),
    )


def get_rt_thread_defaults() -> tuple[int, int]:
    """Return ``(gentle_default_threads, total_logical_cores)`` for CPU ray tracing."""
    if is_native_3d_available():
        mod = _require_native()
        fn = getattr(mod, "rt_thread_info", None)
        if callable(fn):
            default_t, total_t = fn()
            return int(default_t), int(total_t)
    avail = max(1, int(os.cpu_count() or 1))
    if avail <= 2:
        gentle = 1
    elif avail <= 4:
        gentle = avail - 1
    else:
        gentle = avail - 2
    return gentle, avail


class PyRenderJobProtocol(Protocol):
    """Typed interface exposed by ``_native_3d.PyRenderJob``."""

    def width(self) -> int:
        """Return render width in pixels."""
        ...

    def height(self) -> int:
        """Return render height in pixels."""
        ...

    def effective_threads(self) -> int:
        """Return effective worker thread count allocated for this job."""
        ...

    def poll_json(self) -> str:
        """Return serialized ``RenderProgress`` JSON snapshot."""
        ...

    def copy_tonemapped_rgba(
        self,
        exposure_ev: float | None = None,
        tone_mapper: str | None = None,
        bloom_strength: float = 0.0,
        warmth: float = 0.0,
        contrast: float = 1.0,
    ) -> bytes:
        """Copy tone-mapped sRGB RGBA8 pixels from the current accumulation buffer."""
        ...

    def copy_hdr_and_aov_f32_bytes(
        self,
        clear_dirty: bool = True,
    ) -> tuple[bytes, bytes, bytes]:
        """Copy normalized linear HDR, Albedo AOV, and World Normal AOV (`f32` LE bytes)."""
        ...

    def cancel(self) -> None:
        """Request cooperative cancellation across tile workers."""
        ...

    def wait_json(self) -> str:
        """Block without holding the GIL until workers finish and return final JSON status."""
        ...


class NativeSceneSessionProtocol(Protocol):
    """Typed interface exposed by ``_native_3d.NativeSceneSession``."""

    def load_scene(self, scene_json: str) -> str:
        """Load a full SceneIR v1 JSON document and return JSON summary."""
        ...

    def upsert_entities(self, delta_json: str) -> str:
        """Apply a SceneDeltaIR JSON patch and return JSON summary."""
        ...

    def remove_entities(self, ids: list[str]) -> str:
        """Remove entities by ID and return JSON summary."""
        ...

    def summary_json(self) -> str:
        """Return current loaded scene summary as JSON."""
        ...

    def entity_count(self) -> int:
        """Return number of loaded scene entities."""
        ...

    def set_asset_root(self, asset_root: str) -> int:
        """Load ``manifest.json`` and register `.glb` asset directory, returning entry count."""
        ...

    def add_asset_root(self, asset_root: str) -> int:
        """Merge an additional asset root directory without clearing core assets."""
        ...

    def register_texture_rgba(
        self, tex_id: str, width: int, height: int, rgba: bytes
    ) -> None:
        """Upload/register an RGBA8 surface texture referenced by material overrides."""
        ...

    def register_encoded_texture(
        self, tex_id: str, mime_type: str, data: bytes
    ) -> None:
        """Register pre-encoded PNG/JPEG bytes for `.glb` buffer embedding."""
        ...

    def mesh_stats_json(self) -> str:
        """Return compiled 3D mesh statistics JSON."""
        ...

    def export_glb(self, output_path: str) -> int:
        """Export current compiled 3D scene to `.glb` and return bytes written."""
        ...

    def export_obj(self, output_path: str) -> int:
        """Export current compiled 3D scene to `.obj` + `.mtl` and return `.obj` bytes written."""
        ...

    def init_gl(self) -> None:
        """Initialize OpenGL 3.3 Core resources inside active GL context."""
        ...

    def destroy_gl(self) -> None:
        """Release all GPU buffers, textures, and shaders cleanly."""
        ...

    def resize_gl(self, width: int, height: int) -> None:
        """Update framebuffer viewport size in physical pixels."""
        ...

    def render_gl(self) -> None:
        """Render shadow, sky, opaque PBR, and transparent passes."""
        ...

    def set_camera_mode(self, mode: str) -> None:
        """Switch between ``orbit`` and ``walkthrough`` camera modes."""
        ...

    def orbit_drag(self, dx: float, dy: float) -> None:
        """Rotate orbit camera or walkthrough head by pointer delta in pixels."""
        ...

    def pan_drag(self, dx: float, dy: float) -> None:
        """Pan camera parallel to view plane by pointer delta in pixels."""
        ...

    def zoom_scroll(self, delta: float) -> None:
        """Zoom camera by scroll wheel delta."""
        ...

    def walk_move(self, forward: float, right: float, up: float) -> None:
        """Translate camera eye/target incrementally in meters."""
        ...

    def set_camera_preset(self, preset: str) -> None:
        """Apply standard view preset (``iso``, ``top``, ``front``, ``back``, ``left``, ``right``)."""
        ...

    def fit_scene(self) -> None:
        """Fit orbit camera smoothly around the current scene bounding box."""
        ...

    def get_camera_state_json(self) -> str:
        """Serialize the active 3D camera state to JSON."""
        ...

    def set_camera_state_json(self, state_json: str) -> None:
        """Restore the active 3D camera state from JSON."""
        ...

    def jump_to_room(self, x_m: float, y_m: float, floor_z_m: float) -> None:
        """Enter walkthrough mode at eye height (`1.676 m`) above `(x_m, y_m, floor_z_m)`."""
        ...

    def set_render_style(self, style: str) -> None:
        """Set visual style (``textured``, ``clay``, ``sketch``, ``xray``)."""
        ...

    def set_ghost_shell(self, enabled: bool) -> None:
        """Render architectural walls and roofs semi-transparently around opaque framing."""
        ...

    def set_time_of_day(self, hour: float) -> None:
        """Set sun daylight hour (`6.0` to `20.0`)."""
        ...

    def set_sun_angles(
        self,
        azimuth_deg: float | None = None,
        elevation_deg: float | None = None,
    ) -> None:
        """Override sun compass bearing/elevation in **degrees** (or ``None, None`` to clear)."""
        ...

    def set_sky_turbidity(self, turbidity: float) -> None:
        """Set Preetham sky turbidity (`1.7..=10.0`)."""
        ...

    def active_sun_direction(self) -> tuple[float, float, float]:
        """Return active normalized Z-up direction toward the sun."""
        ...

    def set_dollhouse_level(self, level_id: str | None) -> None:
        """Slice display up to the specified level ID (or ``None`` for all levels)."""
        ...

    def set_auto_hide_roofs(self, enabled: bool) -> None:
        """Toggle hiding roofs and top ceilings when viewing from above."""
        ...

    def set_section_plane(
        self,
        enabled: bool,
        normal: tuple[float, float, float],
        offset_m: float,
        show_plane: bool = True,
    ) -> None:
        """Enable/update or disable the vertical/angled 3D section cutting plane."""
        ...

    def clear_section_plane(self) -> None:
        """Disable and clear the active 3D section cutting plane."""
        ...

    def project_world_point(
        self, x_m: float, y_m: float, z_m: float
    ) -> tuple[float, float, float] | None:
        """Project a Z-up world point in meters to OpenGL NDC ``(x, y, z)``, or ``None``."""
        ...

    def scene_bounds(
        self,
    ) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
        """Return ``(bounds_min, bounds_max)`` in Z-up world meters."""
        ...

    def set_ssao_enabled(self, enabled: bool) -> None:
        """Toggle Screen-Space Ambient Occlusion post-processing."""
        ...

    def ssao_enabled(self) -> bool:
        """Return whether SSAO post-processing is enabled."""
        ...

    def set_ground_plane_enabled(self, enabled: bool) -> None:
        """Toggle rendering the shadow-receiving ground plane."""
        ...

    def ground_plane_enabled(self) -> bool:
        """Return whether the shadow-receiving ground plane is enabled."""
        ...

    def set_render_quality(self, quality: str) -> None:
        """Set real-time 3D quality tier (``performance``, ``standard``, or ``studio``)."""
        ...

    def set_exposure_ev(self, ev: float) -> None:
        """Set live photographic exposure compensation in stops (EV)."""
        ...

    def set_tone_mapper(self, mapper: str) -> None:
        """Set active filmic tone mapper (``aces``, ``agx``, or ``reinhard``)."""
        ...

    def set_crease_strength(self, strength: float) -> None:
        """Set architectural crease ink strength (``0.0..1.0``) in Textured mode."""
        ...

    def set_two_point_perspective(self, enabled: bool) -> None:
        """Toggle architectural 2-point perspective (straight vertical edges)."""
        ...

    def set_interior_light_boost(self, boost: float) -> None:
        """Set interior emissive point-light intensity multiplier (``0.0..4.0``)."""
        ...

    def render_offscreen_rgba(self, width: int, height: int) -> bytes:
        """Render the loaded 3D scene headlessly via EGL to tightly packed RGBA8 ``bytes``."""
        ...

    def render_software_rgba(
        self,
        width: int,
        height: int,
        shadows: bool = True,
    ) -> bytes:
        """Render the loaded 3D scene on CPU to tightly packed RGBA8 ``bytes``."""
        ...

    def render_raytrace_rgba(
        self,
        width: int,
        height: int,
        samples: int = 8,
        max_bounces: int = 4,
        exposure_ev: float = 0.0,
        tone_mapper: str = "aces",
        seed: int = 0,
        max_threads: int | None = None,
        sun_time_of_day: float | None = None,
        sun_azimuth_deg: float | None = None,
        sun_elevation_deg: float | None = None,
        sky_turbidity: float | None = None,
        camera_state_json: str | None = None,
        interior_light_boost: float = 1.0,
        two_point_perspective: bool | None = None,
    ) -> bytes:
        """Render the active 3D view via ``estisketch_3d_rt`` CPU path tracing to RGBA8 ``bytes``."""
        ...

    def start_photo_render(
        self,
        width: int,
        height: int,
        samples: int = 32,
        max_bounces: int = 4,
        tile_size: int = 32,
        exposure_ev: float = 0.0,
        tone_mapper: str = "aces",
        seed: int = 0,
        max_threads: int | None = None,
        sun_time_of_day: float | None = None,
        sun_azimuth_deg: float | None = None,
        sun_elevation_deg: float | None = None,
        sky_turbidity: float | None = None,
        camera_state_json: str | None = None,
        interior_light_boost: float = 1.0,
        two_point_perspective: bool | None = None,
    ) -> PyRenderJobProtocol:
        """Launch a progressive foreground CPU path-tracing job for the active 3D view."""
        ...

    def screen_ray(
        self, ndc_x: float, ndc_y: float
    ) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
        """Unproject OpenGL NDC coordinates ``(ndc_x, ndc_y)`` into ``(origin_m, dir_m)``."""
        ...

    def pick_screen(self, ndc_x: float, ndc_y: float) -> str | None:
        """Raycast from NDC screen coordinates and return JSON ``PickHit`` or ``None``."""
        ...

    def pick_ray(
        self,
        origin: tuple[float, float, float],
        direction: tuple[float, float, float],
    ) -> str | None:
        """Raycast in world **meters** and return JSON ``PickHit`` or ``None``."""
        ...

    def set_selected_entities(self, entity_ids: list[str]) -> None:
        """Highlight selected entity IDs in the OpenGL shader pass."""
        ...

    def set_hovered_entity(
        self,
        entity_id: str | None,
        sub_part: str | None,
        sub_part_only: bool,
    ) -> None:
        """Highlight hovered entity or sub-part in the OpenGL shader pass."""
        ...

    def set_transform_preview(
        self,
        entity_id: str,
        pivot_m: tuple[float, float, float],
        delta_pos_m: tuple[float, float, float],
        delta_rot_z_rad: float,
    ) -> None:
        """Apply zero-rebuild GPU model matrix offset for smooth interactive drags."""
        ...

    def clear_transform_preview(self) -> None:
        """Clear any active GPU transform preview matrix override."""
        ...


class _NativeModuleProtocol(Protocol):
    NATIVE_3D_VERSION: str
    SCHEMA_VERSION: int

    def echo_scene_ir(self, scene_json: str) -> str:
        ...

    def summarize_scene_ir(self, scene_json: str) -> str:
        ...

    def scene_mesh_stats(self, scene_json: str) -> str:
        ...

    def export_scene_glb(self, scene_json: str, output_path: str) -> int:
        ...

    def export_scene_obj(
        self,
        scene_json: str,
        output_path: str,
        asset_root: str | None = None,
    ) -> int:
        ...

    def benchmark_scene_bvh(
        self,
        scene_json: str,
        asset_root: str | None = None,
        ray_count: int = 4096,
        verify_rays: int = 64,
    ) -> str:
        ...

    def inspect_3d_asset(self, path: str) -> str:
        ...

    def import_3d_asset_to_glb(self, input_path: str, output_glb_path: str) -> str:
        ...

    def inspect_3d_asset_with_options(self, path: str, options_json: str) -> str:
        ...

    def import_3d_asset_with_options(
        self, input_path: str, output_glb_path: str, options_json: str
    ) -> str:
        ...

    def NativeSceneSession(self) -> NativeSceneSessionProtocol:
        ...


_REQUIRED_SESSION_METHODS: tuple[str, ...] = (
    "load_scene",
    "init_gl",
    "destroy_gl",
    "resize_gl",
    "render_gl",
    "set_camera_preset",
    "set_render_style",
    "set_time_of_day",
    "set_dollhouse_level",
    "set_auto_hide_roofs",
    "set_section_plane",
    "clear_section_plane",
    "project_world_point",
    "scene_bounds",
    "export_obj",
    "set_ssao_enabled",
    "ssao_enabled",
    "set_ground_plane_enabled",
    "ground_plane_enabled",
    "register_encoded_texture",
    "render_offscreen_rgba",
    "render_software_rgba",
    "render_raytrace_rgba",
    "start_photo_render",
)


def _validate_native_module(mod: object) -> str | None:
    """Verify the loaded ``_native_3d`` module exposes required session methods."""
    session_cls = getattr(mod, "NativeSceneSession", None)
    if session_cls is None:
        return (
            "Outdated _native_3d binary: module does not expose NativeSceneSession. "
            "Rebuild the native 3D extension."
        )
    missing = [name for name in _REQUIRED_SESSION_METHODS if not hasattr(session_cls, name)]
    if missing:
        joined = ", ".join(missing)
        return (
            "Outdated _native_3d binary: NativeSceneSession is missing required methods "
            f"({joined}). Rebuild the native 3D extension."
        )
    return None


_NATIVE_MOD: _NativeModuleProtocol | None = None
_LOAD_ERROR: str | None = None

try:
    _imported = importlib.import_module("._native_3d", package=__package__ or "EstiSketch")
    _compat_err = _validate_native_module(_imported)
    if _compat_err is not None:
        _LOAD_ERROR = _compat_err
    else:
        _NATIVE_MOD = cast(_NativeModuleProtocol, _imported)
except (ImportError, OSError) as exc:
    _LOAD_ERROR = str(exc)


def _require_native() -> _NativeModuleProtocol:
    if _NATIVE_MOD is None:
        detail = _LOAD_ERROR or "compiled extension not installed"
        raise RuntimeError(f"EstiSketch._native_3d is not available: {detail}")
    return _NATIVE_MOD


def is_native_3d_available() -> bool:
    """Return ``True`` when the compiled Rust ``_native_3d`` extension loaded cleanly."""
    return _NATIVE_MOD is not None


def native_3d_load_error() -> str | None:
    """Return the import error string if ``_native_3d`` failed to load, else ``None``."""
    return _LOAD_ERROR


def is_source_checkout() -> bool:
    """Return ``True`` when running directly from a source checkout with packaging scripts."""
    if getattr(sys, "frozen", False):
        return False
    try:
        repo_root = Path(__file__).resolve().parents[2]
    except IndexError:
        return False
    return (repo_root / "packaging" / "build_native_3d.py").is_file()


def format_native_3d_unavailable_message(
    detail: str | None = None,
    *,
    source_checkout: bool | None = None,
) -> tuple[str, str | None]:
    """Return ``(message, copyable_command)`` explaining why ``_native_3d`` could not load.

    Args:
        detail: Optional import/load error text from :func:`native_3d_load_error`.
        source_checkout: Optional override for :func:`is_source_checkout`.

    Returns:
        Tuple of user-facing explanatory text and an optional shell command to copy.
    """
    err = (detail or "").strip()
    in_checkout = is_source_checkout() if source_checkout is None else bool(source_checkout)

    shared_lib_tokens = (
        "GLIBC_",
        "GLIBCXX_",
        "CXXABI_",
        "cannot open shared object file",
        "libpython",
    )
    if any(tok in err for tok in shared_lib_tokens):
        msg = (
            "The 3D viewport's native engine could not load because a required system "
            "library is missing or older than the version it was built against (such as "
            "an older GLIBC on this Linux distribution).\n\n"
            "2D drafting continues to work normally. On Linux, try the AppImage, Flatpak, "
            "or Snap package (which bundle compatible runtime libraries), or share the "
            "error details below when reporting this issue."
        )
        cmd: str | None = None
    elif in_checkout and "Outdated _native_3d" in err:
        msg = (
            "The live 3D viewport uses a compiled Rust engine (_native_3d) that is out of "
            "date in this source checkout. 2D drafting continues to work normally.\n\n"
            "Run the command below from the repository root to rebuild the Rust 3D "
            "extension locally using cargo (requires a Rust toolchain and Python "
            "development headers) and install it into src/EstiSketch/:"
        )
        cmd = "python3 packaging/build_native_3d.py"
    elif in_checkout:
        msg = (
            "The live 3D viewport uses a compiled Rust engine (_native_3d) that has not "
            "been built in this source checkout yet. 2D drafting continues to work normally.\n\n"
            "Run the command below from the repository root to compile the Rust 3D "
            "extension locally using cargo (requires a Rust toolchain and Python "
            "development headers) and install it into src/EstiSketch/:"
        )
        cmd = "python3 packaging/build_native_3d.py"
    else:
        msg = (
            "The bundled 3D viewport engine (_native_3d) failed to load in this "
            "installation. 2D drafting continues to work normally.\n\n"
            "Try reinstalling the latest official package (or the AppImage, Flatpak, or "
            "Snap build on Linux). If the problem persists, copy the error details below "
            "when filing a bug report."
        )
        cmd = None

    if err:
        msg = f"{msg}\n\nDetails: {err}"
    return msg, cmd


def native_3d_version() -> str | None:
    """Return compiled native module version string, or ``None`` if unavailable."""
    if _NATIVE_MOD is None:
        return None
    return _NATIVE_MOD.NATIVE_3D_VERSION


def native_schema_version() -> int | None:
    """Return supported SceneIR schema version reported by Rust, or ``None``."""
    if _NATIVE_MOD is None:
        return None
    return _NATIVE_MOD.SCHEMA_VERSION


class SceneMeshStats(TypedDict):
    """Mesh statistics returned by Rust ``scene_mesh_stats``."""

    part_count: int
    vertex_count: int
    triangle_count: int
    bounds_min: list[float]
    bounds_max: list[float]


def echo_scene_ir(scene: SceneIR | str) -> dict[str, Any]:
    """Round-trip a ``SceneIR`` or JSON payload through Rust Serde validation."""
    mod = _require_native()
    payload = scene if isinstance(scene, str) else scene.to_json()
    raw = mod.echo_scene_ir(payload)
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise ValueError("Expected JSON object from _native_3d.echo_scene_ir")
    return cast(dict[str, Any], parsed)


def summarize_scene_ir(scene: SceneIR | str) -> dict[str, object]:
    """Load a ``SceneIR`` in Rust and return its parsed entity count summary."""
    mod = _require_native()
    payload = scene if isinstance(scene, str) else scene.to_json()
    raw = mod.summarize_scene_ir(payload)
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise ValueError("Expected JSON object from _native_3d.summarize_scene_ir")
    return cast(dict[str, object], parsed)


def scene_mesh_stats(scene: SceneIR | str) -> SceneMeshStats:
    """Build 3D scene meshes in Rust headlessly and return vertex/triangle/bounds stats."""
    mod = _require_native()
    payload = scene if isinstance(scene, str) else scene.to_json()
    raw = mod.scene_mesh_stats(payload)
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise ValueError("Expected JSON object from _native_3d.scene_mesh_stats")
    return cast(SceneMeshStats, parsed)


def _parse_asset_inspection(raw_json: str) -> AssetInspection:
    parsed = json.loads(raw_json)
    if not isinstance(parsed, dict):
        raise ValueError("Expected JSON object for AssetInspection")
    size_m = _as_vec3(parsed.get("size_m"), "size_m")
    raw_hull = parsed.get("silhouette_2d_m")
    if not isinstance(raw_hull, list):
        raise ValueError("AssetInspection.silhouette_2d_m must be a list")
    hull: list[tuple[float, float]] = []
    for pt in raw_hull:
        if isinstance(pt, (list, tuple)) and len(pt) >= 2:
            x, y = pt[0], pt[1]
            if isinstance(x, (int, float)) and isinstance(y, (int, float)):
                hull.append((float(x), float(y)))
    mesh_hash = parsed.get("mesh_hash")
    tri_count = parsed.get("triangle_count")
    if not isinstance(mesh_hash, str) or not isinstance(tri_count, int):
        raise ValueError("Malformed AssetInspection fields from native 3D module")
    slots: list[AssetMaterialSlotInfo] = []
    for raw_slot in parsed.get("material_slots") or ():
        if not isinstance(raw_slot, dict):
            continue
        col_raw = raw_slot.get("base_color_srgb") or [0.85, 0.85, 0.85, 1.0]
        if isinstance(col_raw, (list, tuple)) and len(col_raw) >= 4:
            col = (
                float(col_raw[0]),
                float(col_raw[1]),
                float(col_raw[2]),
                float(col_raw[3]),
            )
        else:
            col = (0.85, 0.85, 0.85, 1.0)
        tex = raw_slot.get("albedo_texture")
        slots.append(
            AssetMaterialSlotInfo(
                name=str(raw_slot.get("name") or "Material"),
                base_color_srgb=col,
                roughness=float(raw_slot.get("roughness", 0.55) or 0.55),
                metallic=float(raw_slot.get("metallic", 0.0) or 0.0),
                style=str(raw_slot.get("style") or "solid"),
                albedo_texture=str(tex) if tex else None,
            )
        )

    outer_2d: list[tuple[float, float]] = []
    for pt in parsed.get("symbol_2d_outer") or ():
        if isinstance(pt, (list, tuple)) and len(pt) >= 2:
            outer_2d.append((float(pt[0]), float(pt[1])))

    creases_2d: list[tuple[tuple[float, float], tuple[float, float]]] = []
    for seg in parsed.get("symbol_2d_creases") or ():
        if isinstance(seg, (list, tuple)) and len(seg) >= 2:
            p0, p1 = seg[0], seg[1]
            if all(isinstance(c, (list, tuple)) and len(c) >= 2 for c in (p0, p1)):
                creases_2d.append(
                    ((float(p0[0]), float(p0[1])), (float(p1[0]), float(p1[1])))
                )

    return AssetInspection(
        size_m=size_m,
        silhouette_2d_m=hull,
        mesh_hash=mesh_hash,
        triangle_count=tri_count,
        material_slots=slots,
        symbol_2d_outer=outer_2d,
        symbol_2d_creases=creases_2d,
    )


def inspect_3d_asset(path: str | Path) -> AssetInspection:
    """Inspect a `.glb`, `.gltf`, or `.obj` model via Rust and return dimensions, hull & hash."""
    mod = _require_native()
    return _parse_asset_inspection(mod.inspect_3d_asset(str(path)))


def inspect_3d_asset_with_options(
    path: str | Path,
    *,
    unit_scale: float | None = None,
    z_up_input: bool = False,
    rotate_x_deg: float = 0.0,
    rotate_y_deg: float = 0.0,
    rotate_z_deg: float = 0.0,
    target_size_m: tuple[float, float, float] | None = None,
    max_triangles: int | None = None,
    crease_detail: float = 1.0,
    material_slot_map: dict[str, str] | None = None,
) -> AssetInspection:
    """Inspect `.glb`/`.gltf`/`.obj` applying transform, decimation & slot options."""
    mod = _require_native()
    opts: dict[str, object] = {
        "z_up_input": bool(z_up_input),
        "rotate_x_deg": float(rotate_x_deg),
        "rotate_y_deg": float(rotate_y_deg),
        "rotate_z_deg": float(rotate_z_deg),
        "crease_detail": float(crease_detail),
    }
    if unit_scale is not None:
        opts["unit_scale"] = float(unit_scale)
    if target_size_m is not None:
        opts["target_size_m"] = [float(c) for c in target_size_m]
    if max_triangles is not None:
        opts["max_triangles"] = int(max_triangles)
    if material_slot_map:
        opts["material_slot_map"] = {str(k): str(v) for k, v in material_slot_map.items()}
    return _parse_asset_inspection(
        mod.inspect_3d_asset_with_options(str(path), json.dumps(opts))
    )


def import_3d_asset_to_glb(
    input_path: str | Path, output_glb_path: str | Path
) -> AssetInspection:
    """Load `.glb`/`.gltf`/`.obj`, write normalized `.glb` to ``output_glb_path``, and inspect it."""
    mod = _require_native()
    return _parse_asset_inspection(
        mod.import_3d_asset_to_glb(str(input_path), str(output_glb_path))
    )


def import_3d_asset_with_options(
    input_path: str | Path,
    output_glb_path: str | Path,
    *,
    unit_scale: float | None = None,
    z_up_input: bool = False,
    rotate_x_deg: float = 0.0,
    rotate_y_deg: float = 0.0,
    rotate_z_deg: float = 0.0,
    target_size_m: tuple[float, float, float] | None = None,
    max_triangles: int | None = None,
    crease_detail: float = 1.0,
    material_slot_map: dict[str, str] | None = None,
) -> AssetInspection:
    """Convert `.glb`/`.gltf`/`.obj` with options to normalized `.glb` and return inspection."""
    mod = _require_native()
    opts: dict[str, object] = {
        "z_up_input": bool(z_up_input),
        "rotate_x_deg": float(rotate_x_deg),
        "rotate_y_deg": float(rotate_y_deg),
        "rotate_z_deg": float(rotate_z_deg),
        "crease_detail": float(crease_detail),
    }
    if unit_scale is not None:
        opts["unit_scale"] = float(unit_scale)
    if target_size_m is not None:
        opts["target_size_m"] = [float(c) for c in target_size_m]
    if max_triangles is not None:
        opts["max_triangles"] = int(max_triangles)
    if material_slot_map:
        opts["material_slot_map"] = {str(k): str(v) for k, v in material_slot_map.items()}
    return _parse_asset_inspection(
        mod.import_3d_asset_with_options(
            str(input_path), str(output_glb_path), json.dumps(opts)
        )
    )


def export_scene_glb(scene: SceneIR | str, output_path: str | Path) -> int:
    """Export ``scene`` directly to a binary glTF 2.0 ``.glb`` file via Rust."""
    mod = _require_native()
    payload = scene if isinstance(scene, str) else scene.to_json()
    return mod.export_scene_glb(payload, str(output_path))


def export_scene_obj(
    scene: SceneIR | str,
    output_path: str | Path,
    *,
    asset_root: str | Path | None = None,
) -> int:
    """Export ``scene`` directly to Wavefront ``.obj`` + companion ``.mtl`` via Rust."""
    mod = _require_native()
    payload = scene if isinstance(scene, str) else scene.to_json()
    root_str = str(asset_root) if asset_root is not None else None
    return mod.export_scene_obj(payload, str(output_path), asset_root=root_str)


def benchmark_scene_bvh(
    scene: SceneIR | str,
    *,
    asset_root: str | Path | None = None,
    ray_count: int = 4096,
    verify_rays: int = 64,
) -> dict[str, int | float]:
    """Build a SAH ``SceneBvh`` for ``scene``, trace ``ray_count`` rays, and verify parity.

    Args:
        scene: Compiled :class:`SceneIR` or pre-serialized SceneIR JSON string.
        asset_root: Optional directory containing ``manifest.json`` and ``.glb`` assets.
        ray_count: Number of deterministic rays to trace for throughput measurement.
        verify_rays: Number of leading rays cross-checked against brute-force intersection.

    Returns:
        Dictionary matching Rust ``BvhBenchmarkReport`` (timings in **ms**, throughput in
        ``Mrays/s``, node/triangle counts, and ``brute_force_mismatches``).
    """
    mod = _require_native()
    payload = scene if isinstance(scene, str) else scene.to_json()
    root_str = str(asset_root) if asset_root is not None else None
    raw = mod.benchmark_scene_bvh(
        payload,
        asset_root=root_str,
        ray_count=int(ray_count),
        verify_rays=int(verify_rays),
    )
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise ValueError("Expected JSON object from benchmark_scene_bvh")
    out: dict[str, int | float] = {}
    for k, v in parsed.items():
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            out[str(k)] = v
    return out


ASSETS_3D_DIR: Path = Path(__file__).resolve().parent / "assets_3d"
TEXTURES_DIR: Path = Path(__file__).resolve().parent / "textures"
_BUILTIN_TEXTURE_CACHE: dict[str, tuple[int, int, bytes]] = {}
_BUILTIN_ENCODED_CACHE: dict[str, tuple[str, bytes]] = {}
_BUILTIN_CACHE_LOCK = threading.Lock()
_PREWARM_STARTED: bool = False


def _try_register_encoded(
    session: NativeSceneSessionProtocol,
    tex_id: str,
    mime_type: str,
    data: bytes,
) -> None:
    fn = getattr(session, "register_encoded_texture", None)
    if callable(fn):
        fn(tex_id, mime_type, data)


def _has_pillow() -> bool:
    try:
        import PIL.Image  # noqa: F401
        return True
    except ImportError:
        return False


def _decode_builtin_texture_rgba(path: Path, max_dim: int = 1024) -> tuple[int, int, bytes]:
    """Decode a bundled PNG safely on any thread (never calls ``GdkPixbuf``)."""
    try:
        from PIL import Image

        with Image.open(path) as img:
            conv = img.convert("RGBA")
            w, h = conv.size
            if max(w, h) > max_dim:
                scale = max_dim / float(max(w, h))
                conv = conv.resize(
                    (max(1, int(round(w * scale))), max(1, int(round(h * scale)))),
                    Image.Resampling.LANCZOS,
                )
            return conv.size[0], conv.size[1], conv.tobytes()
    except ImportError:
        from .material_library import _decode_png_pure_python

        return _decode_png_pure_python(path.read_bytes())


def _load_builtin_texture_entries() -> list[tuple[str, str, Path]]:
    """Return ``(tex_id, channel, img_path)`` entries from bundled ``manifest.json``."""
    manifest_path = TEXTURES_DIR / "manifest.json"
    if not manifest_path.is_file():
        return []
    raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries = raw.get("materials") if isinstance(raw, dict) else None
    if not isinstance(entries, list):
        return []

    out: list[tuple[str, str, Path]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        mat_id = str(entry.get("id") or "").strip()
        if not mat_id:
            continue
        for channel in ("albedo", "normal", "roughness"):
            rel_path = str(entry.get(channel) or "").strip()
            if not rel_path:
                continue
            img_path = TEXTURES_DIR / rel_path
            if img_path.is_file():
                out.append((f"builtin/{mat_id}/{channel}", channel, img_path))
    return out


def _ensure_builtin_rgba_decoded(
    entries: Sequence[tuple[str, str, Path]],
) -> dict[str, tuple[int, int, bytes]]:
    """Decode any uncached bundled PBR PNGs (in parallel when Pillow is available)."""
    with _BUILTIN_CACHE_LOCK:
        missing = [
            (tex_id, img_path)
            for tex_id, _channel, img_path in entries
            if tex_id not in _BUILTIN_TEXTURE_CACHE
        ]
        results = {
            tex_id: _BUILTIN_TEXTURE_CACHE[tex_id]
            for tex_id, _channel, _img_path in entries
            if tex_id in _BUILTIN_TEXTURE_CACHE
        }

    if missing:
        decoded: dict[str, tuple[int, int, bytes]] = {}
        if len(missing) > 1 and _has_pillow():
            workers = min(4, max(1, os.cpu_count() or 2))
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = [
                    (tex_id, pool.submit(_decode_builtin_texture_rgba, img_path))
                    for tex_id, img_path in missing
                ]
                for tex_id, fut in futures:
                    decoded[tex_id] = fut.result()
        else:
            for tex_id, img_path in missing:
                decoded[tex_id] = _decode_builtin_texture_rgba(img_path)

        with _BUILTIN_CACHE_LOCK:
            _BUILTIN_TEXTURE_CACHE.update(decoded)
        results.update(decoded)
    return results


def prewarm_builtin_textures_async() -> threading.Thread | None:
    """Decode bundled PBR maps once on a low-priority daemon thread during 2D startup.

    Returns the started background ``threading.Thread``, or ``None`` if pre-warming
    already started or no bundled texture manifest exists.
    """
    global _PREWARM_STARTED
    with _BUILTIN_CACHE_LOCK:
        if _PREWARM_STARTED:
            return None
        _PREWARM_STARTED = True

    entries = _load_builtin_texture_entries()
    if not entries:
        return None

    def _worker() -> None:
        try:
            _ensure_builtin_rgba_decoded(entries)
        except (OSError, ValueError, RuntimeError) as exc:
            warnings.warn(
                f"Background PBR texture pre-warm failed: {exc}",
                UserWarning,
                stacklevel=1,
            )

    thread = threading.Thread(
        target=_worker,
        name="estisketch-pbr-prewarm",
        daemon=True,
    )
    thread.start()
    return thread


def register_builtin_encoded_textures(
    session: NativeSceneSessionProtocol,
    *,
    texture_ids: set[str] | None = None,
) -> int:
    """Lazily encode and register glTF-ready PNG/ORM payloads onto ``session``.

    Deferred until ``.glb`` export so interactive 3D viewport startup never pays
    the CPU cost of pure-Python ``zlib`` ORM packing.
    """
    entries = _load_builtin_texture_entries()
    if texture_ids is not None:
        entries = [item for item in entries if item[0] in texture_ids]
    if not entries:
        return 0

    rgba_map = _ensure_builtin_rgba_decoded(entries)
    registered = 0
    for tex_id, channel, img_path in entries:
        with _BUILTIN_CACHE_LOCK:
            encoded = _BUILTIN_ENCODED_CACHE.get(tex_id)
        if encoded is None:
            w, h, rgba = rgba_map[tex_id]
            if channel == "roughness":
                encoded = ("image/png", pack_roughness_to_orm_png(w, h, rgba))
            else:
                encoded = ("image/png", img_path.read_bytes())
            with _BUILTIN_CACHE_LOCK:
                _BUILTIN_ENCODED_CACHE[tex_id] = encoded
        _try_register_encoded(session, tex_id, encoded[0], encoded[1])
        registered += 1
    return registered


def register_builtin_textures(
    session: NativeSceneSessionProtocol,
    *,
    include_encoded: bool = False,
    texture_ids: set[str] | None = None,
) -> int:
    """Register bundled MaterialCraft structural PBR maps onto ``session``.

    Reads ``TEXTURES_DIR / "manifest.json"`` and uploads each material's
    ``albedo``, ``normal``, and ``roughness`` channels under
    ``builtin/<id>/<channel>``. Decoded RGBA8 payloads are cached in-process;
    glTF-encoded ORM PNG packing is deferred unless ``include_encoded=True``.
    """
    entries = _load_builtin_texture_entries()
    if texture_ids is not None:
        entries = [item for item in entries if item[0] in texture_ids]
    if not entries:
        return 0

    rgba_map = _ensure_builtin_rgba_decoded(entries)
    registered = 0
    for tex_id, _channel, _img_path in entries:
        w, h, rgba = rgba_map[tex_id]
        session.register_texture_rgba(tex_id, w, h, rgba)
        registered += 1

    if include_encoded:
        register_builtin_encoded_textures(session, texture_ids=texture_ids)
    return registered


def register_canvas_textures(
    canvas: object,
    session: NativeSceneSessionProtocol,
    already_registered: set[str] | None = None,
) -> int:
    """Register RGBA8 and glTF-encoded textures referenced by fixture material overrides."""
    from .material_library import decode_texture_rgba, resolve_material_override

    seen = already_registered if already_registered is not None else set()
    registered = 0
    for fx in getattr(canvas, "fixtures", []) or []:
        overrides = getattr(fx, "material_overrides", None)
        if not isinstance(overrides, dict):
            continue
        for raw_ov in overrides.values():
            if not isinstance(raw_ov, dict):
                continue
            resolved, tex_path = resolve_material_override(raw_ov)
            tex_id = str(resolved.get("texture_id") or "").strip()
            if not tex_id or not tex_path or tex_id in seen:
                continue
            p = Path(tex_path)
            if not p.is_file():
                continue
            try:
                w, h, rgba = decode_texture_rgba(tex_path)
                session.register_texture_rgba(tex_id, w, h, rgba)
                ext = p.suffix.lower()
                if ext == ".png":
                    _try_register_encoded(session, tex_id, "image/png", p.read_bytes())
                elif ext in (".jpg", ".jpeg"):
                    _try_register_encoded(session, tex_id, "image/jpeg", p.read_bytes())
                else:
                    _try_register_encoded(
                        session, tex_id, "image/png", encode_rgba_png(w, h, rgba)
                    )
                seen.add(tex_id)
                registered += 1
            except (OSError, ValueError, RuntimeError) as exc:
                warnings.warn(
                    f"Failed to register 3D texture '{tex_path}': {exc}",
                    UserWarning,
                    stacklevel=2,
                )
    return registered


def create_native_session(*, include_encoded: bool = False) -> NativeSceneSessionProtocol:
    """Create a stateful Rust :class:`NativeSceneSession` and register bundled & user assets."""
    from .config import get_config_dir

    session = _require_native().NativeSceneSession()
    if ASSETS_3D_DIR.is_dir():
        session.set_asset_root(str(ASSETS_3D_DIR))
    user_assets_dir = Path(get_config_dir()) / "assets_3d" / "user"
    if user_assets_dir.is_dir():
        session.add_asset_root(str(user_assets_dir))
    register_builtin_textures(session, include_encoded=include_encoded)
    return session


def serialize_delta_for_native(delta: SceneDeltaIR) -> str:
    """Serialize a :class:`SceneDeltaIR` to JSON for ``NativeSceneSession.upsert_entities``."""
    return delta.to_json()


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(tag + data) & 0xFFFFFFFF
    return struct.pack("!I", len(data)) + tag + data + struct.pack("!I", crc)


def encode_rgba_png(width: int, height: int, rgba: bytes) -> bytes:
    """Encode tightly packed RGBA8 pixels (`width * height * 4` bytes) into PNG bytes.

    Uses pure Python standard library (`zlib` + `struct`) with zero external imaging
    dependencies.
    """
    if width <= 0 or height <= 0:
        raise ValueError(f"PNG dimensions must be positive (got {width}x{height})")
    expected = width * height * 4
    if len(rgba) != expected:
        raise ValueError(f"Expected {expected} RGBA bytes, got {len(rgba)}")

    stride = width * 4
    raw_rows = bytearray((stride + 1) * height)
    for y in range(height):
        src_off = y * stride
        dst_off = y * (stride + 1)
        raw_rows[dst_off] = 0  # Filter type 0 (None)
        raw_rows[dst_off + 1:dst_off + 1 + stride] = rgba[src_off:src_off + stride]

    ihdr = struct.pack("!IIBBBBB", width, height, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(raw_rows), level=6)
    return b"".join(
        [
            b"\x89PNG\r\n\x1a\n",
            _png_chunk(b"IHDR", ihdr),
            _png_chunk(b"IDAT", idat),
            _png_chunk(b"IEND", b""),
        ]
    )


def pack_roughness_to_orm_png(width: int, height: int, rgba: bytes) -> bytes:
    """Pack grayscale/RGB roughness (`rgba[0::4]`) into glTF ORM (R=255, G=roughness, B=255)."""
    expected = width * height * 4
    if len(rgba) != expected:
        raise ValueError(f"Expected {expected} RGBA bytes, got {len(rgba)}")
    orm = bytearray(b"\xff" * expected)
    orm[1::4] = rgba[0::4]
    return encode_rgba_png(width, height, bytes(orm))


def write_rgba_png(path: str | Path, width: int, height: int, rgba: bytes) -> int:
    """Encode tightly packed RGBA8 pixels (`width * height * 4` bytes) to a PNG file.

    Args:
        path: Output `.png` path.
        width: Image width in pixels (`> 0`).
        height: Image height in pixels (`> 0`).
        rgba: Tightly packed top-to-bottom RGBA8 pixel bytes.

    Returns:
        Number of PNG bytes written to ``path``.
    """
    payload = encode_rgba_png(width, height, rgba)
    out = Path(path)
    out.write_bytes(payload)
    return len(payload)
