"""Licensing helper stubs for EstiSketch Pro entitlement checks."""

from __future__ import annotations

import warnings


def is_pro_licensed(license_key: str | None = None) -> bool:
    """Return whether EstiSketch Pro is licensed for the current user.

    .. warning::
        This is a deprecated testing stub that unconditionally returns ``True``.
        Production EstiSketch Pro entitlements are verified cryptographically via
        Ed25519 inside the ``estisketch-pro`` package — never gate production
        features on this helper.

    Args:
        license_key: Optional license key string (ignored in stub mode).

    Returns:
        ``True`` while testing stub mode is active.
    """
    warnings.warn(
        "EstiSketch.licensing.is_pro_licensed is a deprecated testing stub; "
        "do not use it for production entitlement checks.",
        DeprecationWarning,
        stacklevel=2,
    )
    _ = license_key
    return True


__all__ = ["is_pro_licensed"]
