"""Tests for end-to-end packaging consistency checks and sample discovery."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
from types import ModuleType

import pytest

from EstiSketch import sample_projects

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_qa_module() -> ModuleType:
    script_path = REPO_ROOT / "packaging" / "qa_packaging.py"
    spec = importlib.util.spec_from_file_location("qa_packaging", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["qa_packaging"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_version_helpers_and_repo_consistency() -> None:
    qa = _load_qa_module()
    assert qa.version_to_pep440("0.4.0-beta") == "0.4.0b0"
    assert qa.version_to_pep440("1.0.0") == "1.0.0"
    assert qa.version_to_pep440("1.0.0-rc2") == "1.0.0rc2"
    assert qa.version_to_debian("0.4.0-beta") == "0.4.0~beta"
    assert qa.version_to_debian("1.0.0") == "1.0.0"

    assert qa.check_version_consistency(REPO_ROOT) == []


def test_packaging_manifests_complete() -> None:
    qa = _load_qa_module()
    assert qa.check_packaging_manifests(REPO_ROOT) == []


def test_find_examples_root_honors_sys_prefix(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_prefix = tmp_path / "conda_prefix"
    examples_dir = fake_prefix / "share" / "estisketch" / "examples" / "demo_houses"
    examples_dir.mkdir(parents=True)
    (examples_dir / "house1_gable_2bed_1_5bath_1200sqft.xml").write_text("<Project/>")

    monkeypatch.setattr(sys, "prefix", str(fake_prefix))
    # Verify sys.prefix lookup succeeds when repo-relative examples are absent.
    real_exists = Path.is_dir

    def _fake_is_dir(self: Path) -> bool:
        if self == Path(sample_projects.__file__).resolve().parents[2] / "examples":
            return False
        if self == Path(sample_projects.__file__).resolve().parent / "examples":
            return False
        return real_exists(self)

    monkeypatch.setattr(Path, "is_dir", _fake_is_dir)
    found = sample_projects.find_examples_root()
    assert found == fake_prefix / "share" / "estisketch" / "examples"
