"""Source profile loading from YAML files."""

from __future__ import annotations

from pathlib import Path

import yaml

from opiko.ingest.models import SourceProfile


def load_profile(
    name: str,
    profiles_dir: str | Path = "profiles",
) -> SourceProfile | None:
    """Load a named source profile from YAML.

    Looks for ``{profiles_dir}/{name}.yaml`` or ``.yml``.
    Returns None if the file does not exist.
    """
    base = Path(profiles_dir)
    for ext in (".yaml", ".yml"):
        path = base / f"{name}{ext}"
        if path.exists():
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
            if data is None:
                return None
            data.setdefault("name", name)
            return SourceProfile(**data)
    return None


def list_profiles(
    profiles_dir: str | Path = "profiles",
) -> list[str]:
    """Return names of all available profiles."""
    base = Path(profiles_dir)
    if not base.is_dir():
        return []
    names: list[str] = []
    for path in sorted(base.iterdir()):
        if path.suffix in (".yaml", ".yml"):
            names.append(path.stem)
    return names
