"""Backwards-compatible re-export for the upgraded 4-step :class:`AssetImportWizard`."""

from __future__ import annotations

from .asset_import_wizard import AssetImportWizard

AssetImportDialog = AssetImportWizard

__all__ = ["AssetImportDialog", "AssetImportWizard"]
