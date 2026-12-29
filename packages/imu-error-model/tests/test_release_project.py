"""A release must select one directory and match the version it builds."""

from pathlib import Path
import tomllib

import pytest

from scripts.release_project import release_project


def test_release_targets(project_root: Path) -> None:
    for manifest in (project_root / "packages").glob("*/pyproject.toml"):
        project = tomllib.loads(manifest.read_text())["project"]
        prefix = "v" if project["name"] == "imu-error-model" else "imu-catalog-v"
        tag = prefix + project["version"]
        assert release_project(tag, project_root) == manifest.parent.relative_to(project_root)
        with pytest.raises(ValueError):
            release_project(tag + ".wrong", project_root)
        ####
    ####
####
