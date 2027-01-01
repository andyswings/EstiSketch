"""Portable ``.esk`` ZIP project archive reader, writer, and asset materializer.

Archive layout::

    project.esk (ZIP)
    ├── manifest.json          # format="esk", version=1, app_version, created_utc
    ├── project.xml            # canonical EstiSketch XML (all 2D, takeoff, and objects)
    ├── views.json             # saved 3D camera, render style, sun hour, SSAO, dollhouse
    ├── overrides_3d.json      # per-entity 3D visual override metadata (rel paths, hashes)
    ├── blueprints/bp_<id>.png # raw underlay image bytes (replaces inline base64 in .esk)
    ├── assets/<id>.glb        # custom imported & Blender-sculpted binary glTF meshes
    ├── sync/blender_state.json# baseline mesh hashes & ESTISKETCH_ID mapping
    └── preview.png            # optional viewport thumbnail

All file paths inside archives are validated against directory traversal.
This module has zero GTK/Cairo dependencies.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path, PurePosixPath
import tempfile
from typing import Callable, cast
import warnings
import xml.etree.ElementTree as ET
import zipfile

from .config import get_config_dir
from .security_utils import (
    GLB_MAGIC,
    ensure_path_within,
    parse_xml_bytes_safe,
    read_zip_member_bounded,
    validate_zip_metadata,
)
from .version import __version__

ESK_FORMAT_VERSION = 1
_ZIP_MAGIC = b"PK\x03\x04"
_ALLOWED_TEX_EXTENSIONS: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".webp"})


def _has_glb_magic(path: Path) -> bool:
    try:
        with path.open("rb") as fh:
            return fh.read(4) == GLB_MAGIC
    except OSError:
        return False


def _trusted_asset_roots(canvas: object) -> list[Path]:
    cfg_dir = Path(get_config_dir())
    roots: list[Path] = [
        cfg_dir / "assets_3d",
        cfg_dir / "assets_3d" / "packs",
        Path(__file__).resolve().parent / "assets_3d",
    ]
    for attr in ("_esk_user_fixtures_dir", "_esk_asset_cache_dir"):
        raw = str(getattr(canvas, attr, "") or "").strip()
        if raw:
            roots.append(Path(raw))
    return roots


def _is_path_within_any_root(path: Path, roots: list[Path]) -> bool:
    for root in roots:
        if not root.exists():
            continue
        try:
            ensure_path_within(path, root)
            return True
        except ValueError:
            continue
    return False


def _is_allowed_embed_glb(
    path: Path,
    canvas: object,
    *,
    extra_roots: list[Path] | None = None,
) -> bool:
    if not path.is_file():
        return False
    roots = _trusted_asset_roots(canvas)
    if extra_roots:
        roots.extend(extra_roots)
    if not _is_path_within_any_root(path, roots):
        warnings.warn(
            f"Refusing to embed GLB outside trusted asset roots: '{path}'",
            UserWarning,
            stacklevel=2,
        )
        return False
    if not _has_glb_magic(path):
        warnings.warn(
            f"Refusing to embed non-GLB file: '{path}'",
            UserWarning,
            stacklevel=2,
        )
        return False
    return True


def _is_allowed_embed_texture(path: Path, canvas: object) -> bool:
    if not path.is_file() or path.suffix.lower() not in _ALLOWED_TEX_EXTENSIONS:
        return False
    cfg_dir = Path(get_config_dir())
    roots: list[Path] = [
        cfg_dir,
        Path(__file__).resolve().parent / "textures",
    ]
    cache_raw = str(getattr(canvas, "_esk_asset_cache_dir", "") or "").strip()
    if cache_raw:
        roots.append(Path(cache_raw))
    return _is_path_within_any_root(path, roots)


def is_esk_archive(filepath: str | Path) -> bool:
    """Return True if ``filepath`` exists and begins with the ZIP magic header ``PK\\x03\\x04``."""
    p = Path(filepath)
    if not p.is_file():
        return False
    try:
        with p.open("rb") as fh:
            return fh.read(4) == _ZIP_MAGIC
    except OSError:
        return False


def resolve_auto_upgrade_save_path(
    filepath: str | Path,
    *,
    default_format: str = "esk",
) -> tuple[str, bool]:
    """Upgrade a legacy ``.xml`` save target to ``.esk`` unless XML is preferred.

    Args:
        filepath: Existing project path being saved.
        default_format: Configured default format key (``"esk"`` or ``"xml"``).

    Returns:
        Tuple of ``(resolved_path, converted)`` where ``converted`` is True
        when a legacy ``.xml`` path was upgraded to ``.esk``.
    """
    fmt = str(default_format or "esk").strip().lower()
    p = Path(filepath)
    if fmt != "xml" and p.suffix.lower() == ".xml":
        return (str(p.with_suffix(".esk")), True)
    return (str(filepath), False)


def _sanitize_archive_relpath(rel_path: str) -> str:
    """Validate and normalize an internal archive POSIX path (blocking ``..`` or roots)."""
    cleaned = rel_path.replace("\\", "/").strip()
    if not cleaned or cleaned.startswith("/"):
        raise ValueError(f"Unsafe archive member path '{rel_path}'")
    posix = PurePosixPath(cleaned)
    if ".." in posix.parts:
        raise ValueError(f"Directory traversal in archive member '{rel_path}'")
    return str(posix)


def _validate_plugin_id(plugin_id: str) -> str:
    """Validate a plugin extension namespace identifier for archive paths."""
    cleaned = str(plugin_id or "").strip()
    if not cleaned or "/" in cleaned or "\\" in cleaned or ".." in cleaned:
        raise ValueError(f"Unsafe plugin extension id '{plugin_id}'")
    return cleaned


def _guess_image_ext(image_data: bytes, orig_path: str) -> str:
    if image_data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if image_data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    ext = Path(orig_path).suffix.lower() if orig_path else ""
    if ext in (".png", ".jpg", ".jpeg", ".webp", ".bmp"):
        return ext
    return ".png"


def _asset_cache_dir(canvas: object) -> Path:
    existing = getattr(canvas, "_esk_asset_cache_dir", None)
    if isinstance(existing, (str, Path)) and str(existing):
        cache_dir = Path(existing)
    else:
        cache_dir = Path(tempfile.mkdtemp(prefix="estisketch_esk_assets_"))
        setattr(canvas, "_esk_asset_cache_dir", str(cache_dir))
    cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir


def materialize_project_assets(canvas: object) -> Path:
    """Write embedded `.glb` payloads on ``canvas`` to a clean local cache directory.

    Returns:
        Path to the temporary asset cache root containing ``assets/*.glb``.
    """
    cache_dir = _asset_cache_dir(canvas)
    for item in getattr(canvas, "custom_assets", []) or []:
        rel = str(getattr(item, "glb_rel_path", "") or "").strip()
        raw = getattr(item, "glb_bytes", None)
        if not rel:
            ident = str(getattr(item, "identifier", "asset"))
            rel = f"assets/{ident}.glb"
            setattr(item, "glb_rel_path", rel)
        safe_rel = _sanitize_archive_relpath(rel)
        dest = cache_dir / safe_rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(raw, (bytes, bytearray)) and raw:
            dest.write_bytes(bytes(raw))
            setattr(item, "resolved_glb_path", str(dest))
        elif dest.is_file():
            setattr(item, "resolved_glb_path", str(dest))

    overrides = getattr(canvas, "overrides_3d", None)
    if isinstance(overrides, dict):
        for ent_id, meta in overrides.items():
            if not isinstance(meta, dict):
                continue
            rel = str(meta.get("glb_rel_path") or f"assets/override_{ent_id}.glb")
            raw = meta.get("glb_bytes")
            safe_rel = _sanitize_archive_relpath(rel)
            dest = cache_dir / safe_rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(raw, (bytes, bytearray)) and raw:
                dest.write_bytes(bytes(raw))
                meta["glb_rel_path"] = safe_rel
                meta["resolved_glb_path"] = str(dest)
            elif dest.is_file():
                meta["resolved_glb_path"] = str(dest)

    return cache_dir


def _json_overrides_metadata(canvas: object) -> dict[str, dict[str, object]]:
    """Return JSON-serializable ``overrides_3d.json`` dict (excluding raw binary bytes)."""
    raw_map = getattr(canvas, "overrides_3d", None)
    if not isinstance(raw_map, dict):
        return {}
    cleaned: dict[str, dict[str, object]] = {}
    for ent_id, entry in raw_map.items():
        if not isinstance(entry, dict):
            continue
        cleaned[str(ent_id)] = {
            str(k): v for k, v in entry.items() if k not in ("glb_bytes", "resolved_glb_path")
        }
    return cleaned


def save_esk_project(
    canvas: object,
    window_width: int,
    window_height: int,
    filepath: str | Path,
    preview_png: bytes | None = None,
) -> None:
    """Serialize ``canvas`` state, blueprints, 3D views, overrides, and `.glb` assets into ``.esk``."""
    from . import project_io

    dest_path = Path(filepath)
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest_path.with_suffix(dest_path.suffix + ".tmp")

    root, blueprint_files, asset_files = project_io.build_project_xml_tree(
        canvas,
        window_width,
        window_height,
        embed_blueprints_inline=False,
    )
    xml_bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True)

    manifest = {
        "format": "esk",
        "version": ESK_FORMAT_VERSION,
        "app_version": __version__,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "project_sha256": hashlib.sha256(xml_bytes).hexdigest(),
    }
    views_obj = getattr(canvas, "views_3d", None)
    views_payload = views_obj if isinstance(views_obj, dict) else {}
    overrides_payload = _json_overrides_metadata(canvas)
    sync_obj = getattr(canvas, "blender_sync_state", None)
    sync_payload = sync_obj if isinstance(sync_obj, dict) else {}

    # Collect referenced user fixture GLBs & material textures for portable .esk archives
    from .fixtures_catalog import FIXTURE_CATALOG
    from .material_library import resolve_material_override

    user_fx_manifest: dict[str, dict[str, object]] = {}
    for fx in getattr(canvas, "fixtures", []) or []:
        sym = str(getattr(fx, "symbol_type", "") or "").lower()
        cpath = str(getattr(fx, "custom_glb_path", "") or "").strip()
        if cpath:
            cpath_obj = Path(cpath)
            if _is_allowed_embed_glb(cpath_obj, canvas):
                raw_custom = cpath_obj.read_bytes()
                sha_prefix = hashlib.sha256(raw_custom).hexdigest()[:12]
                rel_glb = f"assets/user_fixtures/custom_{sha_prefix}.glb"
                asset_files[_sanitize_archive_relpath(rel_glb)] = raw_custom
        spec = FIXTURE_CATALOG.get(sym)
        if spec and spec.get("source_type") in ("user", "pack", "project"):
            glb_abs = str(spec.get("glb_abs_path") or "").strip()
            manifest_root = str(spec.get("manifest_root_dir") or "").strip()
            extra = [Path(manifest_root)] if manifest_root else None
            if glb_abs and _is_allowed_embed_glb(Path(glb_abs), canvas, extra_roots=extra):
                raw_glb = Path(glb_abs).read_bytes()
                sha_prefix = hashlib.sha256(raw_glb).hexdigest()[:12]
                rel_glb = f"custom_{sha_prefix}.glb"
                arch_glb = f"assets/user_fixtures/{rel_glb}"
                asset_files[_sanitize_archive_relpath(arch_glb)] = raw_glb
                user_fx_manifest[sym] = {
                    "label": spec.get("label", sym),
                    "category": spec.get("category", "living_furniture"),
                    "tags": list(spec.get("tags") or []),
                    "short_tag": spec.get("short_tag", sym[:4].upper()),
                    "generator": "glb",
                    "glb": rel_glb,
                    "license": spec.get("license", "User Import"),
                    "source": spec.get("source", "User Import"),
                    "native_size_m": spec.get("native_size_m", [1.0, 1.0, 1.0]),
                    "default_size_in": [
                        spec.get("width", 24.0),
                        spec.get("depth", 24.0),
                        spec.get("height", 30.0),
                    ],
                    "default_elevation_in": float(spec.get("elevation", 0.0) or 0.0),
                    "mount_surface": spec.get("mount_surface", "auto"),
                    "aspect_lock": bool(spec.get("aspect_lock", False)),
                    "tri_count": int(spec.get("tri_count", 0) or 0),
                    "anchor": "bottom_center",
                    "recolor_slots": list(spec.get("recolor_slots") or []),
                    "symbol_2d": spec.get(
                        "symbol_2d", {"mode": "polylines", "outer": [], "creases": []}
                    ),
                }
        mat_ov = getattr(fx, "material_overrides", None)
        if isinstance(mat_ov, dict):
            for ov in mat_ov.values():
                if not isinstance(ov, dict):
                    continue
                _res_kw, tex_p = resolve_material_override(ov)
                if tex_p and _is_allowed_embed_texture(Path(tex_p), canvas):
                    tex_name = Path(tex_p).name
                    arch_tex = f"materials/{tex_name}"
                    asset_files[_sanitize_archive_relpath(arch_tex)] = Path(tex_p).read_bytes()
    if user_fx_manifest:
        asset_files["assets/user_fixtures/manifest.json"] = json.dumps(
            {"schema_version": 2, "assets": user_fx_manifest},
            indent=2,
            sort_keys=True,
        ).encode("utf-8")

    # Collect Tier 2A override `.glb` blobs alongside custom asset `.glb` files
    raw_overrides = getattr(canvas, "overrides_3d", None)
    if isinstance(raw_overrides, dict):
        for ent_id, meta in raw_overrides.items():
            if not isinstance(meta, dict):
                continue
            rel = str(meta.get("glb_rel_path") or f"assets/override_{ent_id}.glb")
            blob = meta.get("glb_bytes")
            if isinstance(blob, (bytes, bytearray)) and blob:
                asset_files[_sanitize_archive_relpath(rel)] = bytes(blob)
            else:
                res_p = meta.get("resolved_glb_path")
                if isinstance(res_p, str) and Path(res_p).is_file():
                    asset_files[_sanitize_archive_relpath(rel)] = Path(res_p).read_bytes()

    with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps(manifest, indent=2, sort_keys=True))
        zf.writestr("project.xml", xml_bytes)
        zf.writestr("views.json", json.dumps(views_payload, indent=2, sort_keys=True))
        zf.writestr("overrides_3d.json", json.dumps(overrides_payload, indent=2, sort_keys=True))
        zf.writestr("sync/blender_state.json", json.dumps(sync_payload, indent=2, sort_keys=True))
        for rel, data in sorted(blueprint_files.items()):
            zf.writestr(_sanitize_archive_relpath(rel), data)
        for rel, data in sorted(asset_files.items()):
            zf.writestr(_sanitize_archive_relpath(rel), data)
        raw_ext = getattr(canvas, "plugin_extensions", None)
        if isinstance(raw_ext, dict):
            for plugin_id in sorted(raw_ext.keys()):
                plugin_files = raw_ext[plugin_id]
                if not isinstance(plugin_files, dict):
                    continue
                safe_pid = _validate_plugin_id(plugin_id)
                for rel_path in sorted(plugin_files.keys()):
                    payload = plugin_files[rel_path]
                    if not isinstance(payload, (bytes, bytearray)):
                        continue
                    safe_rel = _sanitize_archive_relpath(str(rel_path))
                    zf.writestr(f"extensions/{safe_pid}/{safe_rel}", bytes(payload))
        if preview_png:
            zf.writestr("preview.png", preview_png)

    tmp_path.replace(dest_path)


def open_esk_project(canvas: object, filepath: str | Path) -> tuple[int, int]:
    """Load an EstiSketch ``.esk`` ZIP archive into ``canvas`` and return window ``(w, h)``."""
    from . import project_io

    src_path = Path(filepath)
    with zipfile.ZipFile(src_path, "r") as zf:
        validate_zip_metadata(zf)
        running_total = [0]
        names = set(zf.namelist())
        if "project.xml" not in names:
            raise ValueError(f"Archive '{src_path}' is missing required project.xml")
        for member in names:
            _sanitize_archive_relpath(member)

        xml_bytes = read_zip_member_bounded(zf, "project.xml", running_total=running_total)
        root = parse_xml_bytes_safe(xml_bytes)

        def _read_member(rel_path: str) -> bytes | None:
            safe = _sanitize_archive_relpath(rel_path)
            if safe in names:
                return read_zip_member_bounded(zf, safe, running_total=running_total)
            return None

        win_w, win_h = project_io.load_project_xml_root(
            canvas, root, archive_reader=cast(Callable[[str], bytes | None], _read_member)
        )

        # Restore 3D views metadata
        if "views.json" in names:
            loaded_views = json.loads(
                read_zip_member_bounded(zf, "views.json", running_total=running_total).decode("utf-8")
            )
            if isinstance(loaded_views, dict):
                setattr(canvas, "views_3d", loaded_views)

        # Restore Tier 2A 3D overrides & embedded GLB bytes
        restored_overrides: dict[str, dict[str, object]] = {}
        if "overrides_3d.json" in names:
            raw_ov = json.loads(
                read_zip_member_bounded(
                    zf, "overrides_3d.json", running_total=running_total
                ).decode("utf-8")
            )
            if isinstance(raw_ov, dict):
                for ent_id, meta in raw_ov.items():
                    if not isinstance(meta, dict):
                        continue
                    item_dict: dict[str, object] = {str(k): v for k, v in meta.items()}
                    rel = str(item_dict.get("glb_rel_path") or f"assets/override_{ent_id}.glb")
                    blob = _read_member(rel)
                    if blob is not None:
                        item_dict["glb_bytes"] = blob
                    restored_overrides[str(ent_id)] = item_dict
        setattr(canvas, "overrides_3d", restored_overrides)

        # Restore Blender baseline sync state
        if "sync/blender_state.json" in names:
            loaded_sync = json.loads(
                read_zip_member_bounded(
                    zf, "sync/blender_state.json", running_total=running_total
                ).decode("utf-8")
            )
            if isinstance(loaded_sync, dict):
                setattr(canvas, "blender_sync_state", loaded_sync)

        # Restore embedded user fixture `.glb` files & textures into the project cache directory
        cache_dir = _asset_cache_dir(canvas)
        user_fx_dir = cache_dir / "assets" / "user_fixtures"
        has_user_fx = False
        for member in sorted(names):
            if member.startswith("assets/user_fixtures/") and not member.endswith("/"):
                safe = _sanitize_archive_relpath(member)
                dest = cache_dir / safe
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(read_zip_member_bounded(zf, safe, running_total=running_total))
                has_user_fx = True
            elif member.startswith("materials/") and not member.endswith("/"):
                safe = _sanitize_archive_relpath(member)
                dest = cache_dir / safe
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(read_zip_member_bounded(zf, safe, running_total=running_total))
        if has_user_fx:
            setattr(canvas, "_esk_user_fixtures_dir", str(user_fx_dir))
            from .fixtures_catalog import load_manifest_into_catalog

            manifest_file = user_fx_dir / "manifest.json"
            if manifest_file.is_file():
                load_manifest_into_catalog(manifest_file, source_type="project")
        for fx in getattr(canvas, "fixtures", []) or []:
            cpath = str(getattr(fx, "custom_glb_path", "") or "").strip()
            if cpath and not Path(cpath).is_file():
                cand = user_fx_dir / Path(cpath).name
                if cand.is_file():
                    fx.custom_glb_path = str(cand)

        # Restore opaque plugin archive extensions non-destructively
        restored_ext: dict[str, dict[str, bytes]] = {}
        for member in sorted(names):
            if not member.startswith("extensions/") or member.endswith("/"):
                continue
            parts = PurePosixPath(_sanitize_archive_relpath(member)).parts
            if len(parts) < 3 or parts[0] != "extensions":
                continue
            pid = _validate_plugin_id(parts[1])
            rel = "/".join(parts[2:])
            restored_ext.setdefault(pid, {})[rel] = read_zip_member_bounded(
                zf, member, running_total=running_total
            )
        setattr(canvas, "plugin_extensions", restored_ext)

    materialize_project_assets(canvas)
    return (win_w, win_h)


def blueprint_archive_relpath(identifier: str, image_data: bytes, image_path: str) -> str:
    """Return canonical archive relative path ``blueprints/bp_<id>.<ext>``."""
    safe_id = (identifier or "bp").replace("/", "_").replace("\\", "_")
    ext = _guess_image_ext(image_data, image_path)
    return f"blueprints/{safe_id}{ext}"
