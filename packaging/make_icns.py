#!/usr/bin/env python3
"""Package PNG icon files into a macOS .icns container (stdlib only)."""

from __future__ import annotations

import struct
import sys
from pathlib import Path
from typing import Sequence

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

ICNS_PNG_TYPES: dict[int, bytes] = {
    128: b"ic07",
    256: b"ic08",
    512: b"ic09",
    1024: b"ic10",
}


def pngs_to_icns(png_paths: Sequence[Path], icns_path: Path) -> None:
    """Wrap one or more square PNG icons into a macOS ``.icns`` file.

    Args:
        png_paths: Input PNG files with square dimensions in ``{128, 256, 512, 1024}``.
        icns_path: Destination ``.icns`` file path.

    Raises:
        ValueError: If no inputs are given, a file is not a valid supported PNG,
            or duplicate dimensions are supplied.
    """
    if not png_paths:
        raise ValueError("At least one PNG icon path is required")

    chunks: list[bytes] = []
    seen_sizes: set[int] = set()

    for png_path in png_paths:
        png_data = png_path.read_bytes()
        if len(png_data) < 24:
            raise ValueError(f"{png_path} is not a valid PNG file")
        if png_data[:8] != PNG_SIGNATURE or png_data[12:16] != b"IHDR":
            raise ValueError(f"{png_path} is not a valid PNG file")

        width, height = struct.unpack(">II", png_data[16:24])
        if width != height or width not in ICNS_PNG_TYPES:
            supported = ", ".join(str(s) for s in sorted(ICNS_PNG_TYPES))
            raise ValueError(
                f"{png_path} dimensions must be square and one of {{{supported}}}, "
                f"got {width}x{height}"
            )
        if width in seen_sizes:
            raise ValueError(f"Duplicate ICNS PNG size {width}x{height}: {png_path}")
        seen_sizes.add(width)

        ostype = ICNS_PNG_TYPES[width]
        chunk_len = 8 + len(png_data)
        chunks.append(ostype + struct.pack(">I", chunk_len) + png_data)

    payload = b"".join(chunks)
    header = b"icns" + struct.pack(">I", 8 + len(payload))
    icns_path.parent.mkdir(parents=True, exist_ok=True)
    icns_path.write_bytes(header + payload)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for converting PNG icons to ``.icns``."""
    args = sys.argv[1:] if argv is None else argv
    if len(args) < 2:
        print(
            "Usage: make_icns.py <output.icns> <input1.png> [<input2.png> ...]",
            file=sys.stderr,
        )
        return 1
    icns_path = Path(args[0])
    png_paths = [Path(p) for p in args[1:]]
    pngs_to_icns(png_paths, icns_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
