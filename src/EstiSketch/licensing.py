"""Licensing helper stubs for EstiSketch Pro entitlement checks."""

from __future__ import annotations


def is_pro_licensed(license_key: str | None = None) -> bool:
    """Return whether EstiSketch Pro is licensed for the current user.

    This is a temporary testing stub that unconditionally returns ``True``.
    Its internals will later be replaced with HTTPS license key verification.

    Args:
        license_key: Optional license key string to verify once HTTPS
            verification is implemented.

    Returns:
        ``True`` while testing stub mode is active.
    """
    _ = license_key
    return True


__all__ = ["is_pro_licensed"]
