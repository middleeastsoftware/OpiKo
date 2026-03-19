"""Tests for source profile loading."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from opiko.shared.profiles import list_profiles, load_profile


@pytest.fixture()
def profiles_dir(tmp_path: Path) -> Path:
    default = {
        "name": "default",
        "description": "Default profile",
        "chunking": {
            "strategy": "recursive",
            "chunk_size": 512,
            "chunk_overlap": 50,
        },
        "enrichment": {
            "summary_enabled": False,
            "entities_enabled": False,
            "keywords_enabled": False,
        },
    }
    (tmp_path / "default.yaml").write_text(yaml.dump(default))

    legal = {
        "name": "legal",
        "description": "Legal docs",
        "chunking": {
            "strategy": "recursive",
            "chunk_size": 256,
            "chunk_overlap": 100,
        },
    }
    (tmp_path / "legal.yaml").write_text(yaml.dump(legal))
    return tmp_path


def test_load_existing_profile(profiles_dir: Path) -> None:
    profile = load_profile("default", profiles_dir=profiles_dir)
    assert profile is not None
    assert profile.name == "default"
    assert profile.chunking.strategy == "recursive"
    assert profile.chunking.chunk_size == 512
    assert profile.chunking.chunk_overlap == 50
    assert profile.enrichment.summary_enabled is False


def test_load_nonexistent_returns_none(profiles_dir: Path) -> None:
    result = load_profile("nonexistent", profiles_dir=profiles_dir)
    assert result is None


def test_list_profiles(profiles_dir: Path) -> None:
    names = list_profiles(profiles_dir=profiles_dir)
    assert "default" in names
    assert "legal" in names
    assert len(names) == 2


def test_invalid_yaml_raises(tmp_path: Path) -> None:
    bad = {
        "name": "bad",
        "chunking": {"strategy": "recursive", "chunk_size": 50, "chunk_overlap": 100},
    }
    (tmp_path / "bad.yaml").write_text(yaml.dump(bad))
    with pytest.raises(ValueError):
        load_profile("bad", profiles_dir=tmp_path)


def test_load_full_example_profile() -> None:
    """full_example.yaml loads correctly with all fields populated."""
    profile = load_profile("full_example", profiles_dir="profiles")
    assert profile is not None
    assert profile.name == "full_example"
    assert profile.description != ""
    # Chunking
    assert profile.chunking.strategy == "recursive"
    assert profile.chunking.chunk_size == 512
    assert profile.chunking.chunk_overlap == 50
    # Enrichment
    assert profile.enrichment.summary_enabled is False
    assert profile.enrichment.entities_enabled is False
    assert profile.enrichment.keywords_enabled is False
    # Sources
    assert len(profile.sources) == 2
    assert profile.sources[0].type == "path"
    assert profile.sources[1].type == "s3"
    assert profile.sources[1].bucket == "my-bucket"
