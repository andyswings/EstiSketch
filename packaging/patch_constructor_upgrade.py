#!/usr/bin/env python3
"""Patch Constructor installer templates/scripts for clean in-place EstiSketch upgrades.

Constructor's default Windows (`.exe` / NSIS) and macOS (`.pkg`) installers refuse
to install into a non-empty or already-existing target directory.  This helper
patches both platforms so verified existing EstiSketch installations are replaced
in-place (while preserving user settings and unrelated non-EstiSketch directories).
"""

from __future__ import annotations

import argparse
from pathlib import Path
import re
import sys

_REPO_ROOT = Path(__file__).resolve().parent.parent


def _read_major_from_version_str(raw: str) -> int:
    head = str(raw or "").strip().lstrip("vV").split(".", 1)[0]
    digits = "".join(ch for ch in head if ch.isdigit())
    return int(digits) if digits else 1


def _default_app_major_version() -> int:
    ver_file = _REPO_ROOT / "src" / "EstiSketch" / "version.py"
    if ver_file.is_file():
        text = ver_file.read_text(encoding="utf-8")
        match = re.search(r'^__version__\s*=\s*["\']([^"\']+)["\']', text, re.MULTILINE)
        if match:
            return _read_major_from_version_str(match.group(1))
    return 1


_NSIS_UNINSTALL_HELPER = r"""
Function _es_strip_quotes
    Exch $R0
    Push $R1
    StrLen $R1 $R0
    ${If} $R1 >= 2
        StrCpy $R1 $R0 1 0
        ${If} $R1 == '"'
            StrCpy $R0 $R0 "" 1
        ${EndIf}
        StrLen $R1 $R0
        ${If} $R1 >= 1
            IntOp $R1 $R1 - 1
            StrCpy $R1 $R0 1 $R1
            ${If} $R1 == '"'
                StrCpy $R0 $R0 -1
            ${EndIf}
        ${EndIf}
    ${EndIf}
    Pop $R1
    Exch $R0
FunctionEnd

Function _es_uninstall_reg_hive
    ; Expects root hive ("HKCU" or "HKLM") on stack; scans for EstiSketch keys.
    Exch $R9
    Push $R0
    Push $R1
    Push $R2
    Push $R3
    StrCpy $R0 0
    _es_enum_loop:
        ${If} $R9 == "HKCU"
            EnumRegKey $R1 HKCU "SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall" $R0
        ${Else}
            EnumRegKey $R1 HKLM "SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall" $R0
        ${EndIf}
        ${If} $R1 == ""
            Goto _es_enum_done
        ${EndIf}
        IntOp $R0 $R0 + 1
        StrCpy $R2 $R1 11
        ${If} $R1 == "EstiSketch"
        ${OrIf} $R2 == "EstiSketch "
            ${If} $R9 == "HKCU"
                ReadRegStr $R3 HKCU \
                    "SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\$R1" "UninstallString"
            ${Else}
                ReadRegStr $R3 HKLM \
                    "SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\$R1" "UninstallString"
            ${EndIf}
            ${If} $R3 != ""
                Push $R3
                Call _es_strip_quotes
                Pop $R3
                ${If} ${FileExists} "$R3"
                    ${Print} "Removing previous EstiSketch installation ($R1)..."
                    ExecWait '"$R3" /S'
                ${EndIf}
            ${EndIf}
        ${EndIf}
        Goto _es_enum_loop
    _es_enum_done:
    Pop $R3
    Pop $R2
    Pop $R1
    Pop $R0
    Pop $R9
FunctionEnd

Function _es_preserve_same_major_license
    Push $R0
    Push $R1
    Push $R2
    Push $R3
    ; Extract major version digits before the first '.' in ${VERSION}
    StrCpy $R0 ""
    StrCpy $R1 0
    _es_ver_loop:
        StrCpy $R2 "${VERSION}" 1 $R1
        ${If} $R2 == ""
        ${OrIf} $R2 == "."
            Goto _es_ver_done
        ${EndIf}
        StrCpy $R0 "$R0$R2"
        IntOp $R1 $R1 + 1
        Goto _es_ver_loop
    _es_ver_done:
    ${If} $R0 != ""
    ${AndIf} ${FileExists} "$INSTDIR\conda-meta\estisketch-$R0.*.json"
        StrCpy $R3 "$PROFILE\.config\estisketch_pro\license.key"
        ${IfNot} ${FileExists} "$R3"
            ${If} ${FileExists} "$INSTDIR\estisketch_pro\license.key"
                CreateDirectory "$PROFILE\.config\estisketch_pro"
                CopyFiles /SILENT "$INSTDIR\estisketch_pro\license.key" "$R3"
            ${ElseIf} ${FileExists} "$INSTDIR\license.key"
                CreateDirectory "$PROFILE\.config\estisketch_pro"
                CopyFiles /SILENT "$INSTDIR\license.key" "$R3"
            ${EndIf}
        ${EndIf}
    ${EndIf}
    Pop $R3
    Pop $R2
    Pop $R1
    Pop $R0
FunctionEnd

Function EstiSketchUninstallPrevious
    Push $R0
    Push $R1
    Call _es_preserve_same_major_license
    ${If} $NO_REGISTRY != "1"
        Push "HKCU"
        Call _es_uninstall_reg_hive
        Push "HKLM"
        Call _es_uninstall_reg_hive
    ${EndIf}
    ${If} ${FileExists} "$INSTDIR\Uninstall-EstiSketch.exe"
        ${Print} "Running existing uninstaller in $INSTDIR..."
        ExecWait '"$INSTDIR\Uninstall-EstiSketch.exe" /S _?=$INSTDIR'
    ${EndIf}
    ${If} ${FileExists} "$INSTDIR\conda-meta\estisketch-*.json"
    ${OrIf} ${FileExists} "$INSTDIR\Scripts\estisketch.exe"
    ${OrIf} ${FileExists} "$INSTDIR\Uninstall-EstiSketch.exe"
        ${Print} "Cleaning replaced EstiSketch directory '$INSTDIR'..."
        RMDir /r "$INSTDIR"
    ${EndIf}
    Pop $R1
    Pop $R0
FunctionEnd
""".lstrip("\n")

_NSIS_ON_DIR_RE = re.compile(
    r"(Function\s+OnDirectoryLeave\s*\r?\n\s*"
    r'\$\{If\}\s+\$\{IsNonEmptyDirectory\}\s+"\$InstDir"\s*\r?\n)'
    r"(.*?)"
    r"(\r?\n\s*\$\{EndIf\})",
    re.DOTALL,
)

_NSIS_SECTION_INSTALL_RE = re.compile(
    r'(Section\s+"Install".*?!insertmacro\s+FindWindowsBinaries[^\r\n]*\r?\n)',
    re.DOTALL,
)

_MACOS_PREINSTALL_BLOCK_RE = re.compile(
    r'(if\s+\[\[\s+-e\s+"\$PREFIX"\s+\]\]\s*;\s*then\r?\n)'
    r"(.*?)"
    r'(\r?\nfi(?:\r?\n|$))',
    re.DOTALL,
)


def patch_nsis_template_text(template_text: str) -> str:
    """Return a patched Constructor ``main.nsi.tmpl`` allowing safe in-place upgrades."""
    if "Function EstiSketchUninstallPrevious" in template_text:
        return template_text

    dir_match = _NSIS_ON_DIR_RE.search(template_text)
    if dir_match is None or "Abort" not in dir_match.group(2):
        raise RuntimeError(
            "Unable to locate OnDirectoryLeave IsNonEmptyDirectory block in NSIS template"
        )

    orig_abort_body = dir_match.group(2)
    indented_abort = "\n".join(
        f"    {line}" if line.strip() else ""
        for line in orig_abort_body.splitlines()
    )
    replacement_dir = (
        f"{dir_match.group(1)}"
        '        ${If} ${FileExists} "$InstDir\\Uninstall-EstiSketch.exe"\n'
        '        ${OrIf} ${FileExists} "$InstDir\\Scripts\\estisketch.exe"\n'
        '        ${OrIf} ${FileExists} "$InstDir\\conda-meta\\estisketch-*.json"\n'
        "            ${IfNot} ${Silent}\n"
        "                MessageBox MB_OKCANCEL|MB_ICONQUESTION \\\n"
        '                    "An existing EstiSketch installation was found in \'$INSTDIR\'.'
        '$\\n$\\nClick OK to replace it with ${NAME} ${VERSION} '
        '(your projects and settings are preserved)." \\\n'
        "                    /SD IDOK IDOK _es_dir_replace_ok\n"
        "                Abort\n"
        "            _es_dir_replace_ok:\n"
        "            ${EndIf}\n"
        "        ${Else}\n"
        f"{indented_abort}\n"
        "        ${EndIf}"
        f"{dir_match.group(3)}"
    )
    patched = "".join(
        [
            template_text[: dir_match.start()],
            replacement_dir,
            template_text[dir_match.end():],
        ]
    )

    sec_match = _NSIS_SECTION_INSTALL_RE.search(patched)
    if sec_match is None:
        raise RuntimeError(
            'Unable to locate Section "Install" / FindWindowsBinaries anchor in NSIS template'
        )
    patched = "".join(
        [
            patched[: sec_match.start()],
            _NSIS_UNINSTALL_HELPER,
            "\n",
            sec_match.group(1),
            "    Call EstiSketchUninstallPrevious\n",
            patched[sec_match.end():],
        ]
    )
    return patched


def generate_nsis_template(output_path: Path) -> Path:
    """Locate the installed Constructor NSIS template, patch it, and write ``output_path``."""
    import constructor  # type: ignore[import-not-found]

    src_tmpl = Path(constructor.__file__).resolve().parent / "nsis" / "main.nsi.tmpl"
    if not src_tmpl.is_file():
        raise FileNotFoundError(f"Constructor NSIS template not found: {src_tmpl}")
    raw = src_tmpl.read_text(encoding="utf-8")
    patched = patch_nsis_template_text(raw)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(patched, encoding="utf-8")
    return output_path


def patch_macos_preinstall_text(
    script_text: str,
    new_major_version: int | None = None,
) -> str:
    """Patch Constructor's macOS ``preinstall`` script to replace existing EstiSketch installs.

    If a same-major EstiSketch prefix is being replaced and holds an in-prefix
    ``license.key`` without a user-config copy yet, preserves it into
    ``$XDG_CONFIG_HOME/estisketch_pro/license.key`` before removing ``$PREFIX``.
    """
    if 'conda-meta/estisketch-' in script_text:
        return script_text

    match = _MACOS_PREINSTALL_BLOCK_RE.search(script_text)
    if match is None or "exit 1" not in match.group(2):
        raise RuntimeError(
            'Unable to locate `if [[ -e "$PREFIX" ]]; then ... exit 1; fi` block in preinstall'
        )

    target_major = (
        int(new_major_version)
        if new_major_version is not None
        else _default_app_major_version()
    )
    orig_body = match.group(2)
    indented_orig = "\n".join(
        f"    {line}" if line.strip() else ""
        for line in orig_body.splitlines()
    )
    replacement = (
        f"{match.group(1)}"
        f'    NEW_MAJOR="{target_major}"\n'
        '    if [[ -d "$PREFIX/conda-meta" ]] && '
        '(compgen -G "$PREFIX/conda-meta/estisketch-*.json" >/dev/null 2>&1 || '
        '[[ -x "$PREFIX/bin/estisketch" ]]); then\n'
        '        if compgen -G "$PREFIX/conda-meta/estisketch-${NEW_MAJOR}.*.json" '
        ">/dev/null 2>&1; then\n"
        '            CFG_ROOT="${XDG_CONFIG_HOME:-$HOME/.config}"\n'
        '            DEST_KEY="$CFG_ROOT/estisketch_pro/license.key"\n'
        '            if [[ ! -s "$DEST_KEY" ]]; then\n'
        '                for CAND_KEY in "$PREFIX/estisketch_pro/license.key" '
        '"$PREFIX/license.key"; do\n'
        '                    if [[ -s "$CAND_KEY" ]]; then\n'
        '                        mkdir -p "$(dirname "$DEST_KEY")"\n'
        '                        cp -f "$CAND_KEY" "$DEST_KEY"\n'
        '                        chmod 600 "$DEST_KEY" || true\n'
        "                        break\n"
        "                    fi\n"
        "                done\n"
        "            fi\n"
        "        fi\n"
        '        logger -p "install.info" '
        '"Replacing existing EstiSketch installation at $PREFIX" || '
        'echo "Replacing existing EstiSketch installation at $PREFIX"\n'
        '        rm -rf "$PREFIX"\n'
        "    else\n"
        f"{indented_orig}\n"
        "    fi"
        f"{match.group(3)}"
    )
    return "".join(
        [
            script_text[: match.start()],
            replacement,
            script_text[match.end():],
        ]
    )


def patch_macos_pkg_dir(
    expanded_pkg_dir: Path,
    app_version: str | None = None,
) -> int:
    """Patch every Constructor ``preinstall`` check script under ``expanded_pkg_dir``."""
    if not expanded_pkg_dir.is_dir():
        raise FileNotFoundError(f"Expanded macOS pkg directory not found: {expanded_pkg_dir}")
    new_major = (
        _read_major_from_version_str(app_version)
        if app_version is not None
        else _default_app_major_version()
    )
    patched_count = 0
    for candidate in sorted(expanded_pkg_dir.rglob("preinstall*")):
        if not candidate.is_file():
            continue
        text = candidate.read_text(encoding="utf-8", errors="replace")
        if '[[ -e "$PREFIX" ]]' in text and "exit 1" in text:
            updated = patch_macos_preinstall_text(text, new_major_version=new_major)
            if updated != text:
                candidate.write_text(updated, encoding="utf-8")
                patched_count += 1
    if patched_count == 0:
        raise RuntimeError(
            f"No Constructor preinstall script with $PREFIX check found in {expanded_pkg_dir}"
        )
    return patched_count


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for Windows NSIS and macOS PKG upgrade patching."""
    parser = argparse.ArgumentParser(
        description="Patch Conda Constructor installers for clean in-place upgrades."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--generate-nsis-template",
        type=Path,
        metavar="OUT_TMPL",
        help="Write patched Constructor main.nsi.tmpl to OUT_TMPL",
    )
    group.add_argument(
        "--patch-macos-pkg-dir",
        type=Path,
        metavar="PKG_DIR",
        help="Patch preinstall scripts inside an expanded .pkg directory",
    )
    parser.add_argument(
        "--app-version",
        type=str,
        default=None,
        help="Target EstiSketch version for same-major Pro license preservation",
    )
    args = parser.parse_args(argv)
    if args.generate_nsis_template is not None:
        out = generate_nsis_template(args.generate_nsis_template)
        print(f"Wrote patched EstiSketch NSIS template: {out}")
        return 0
    count = patch_macos_pkg_dir(args.patch_macos_pkg_dir, app_version=args.app_version)
    print(f"Patched {count} macOS preinstall script(s) for in-place EstiSketch upgrades")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
