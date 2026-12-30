"""Exercise release selection in a temporary repository with independent tags."""

from pathlib import Path
import shutil
import subprocess

from build.util import project_wheel_metadata
import pytest

from scripts.release_project import release_project


def test_release_targets(project_root: Path, tmp_path: Path) -> None:
    """A simulator release follows its own tag, even with a newer catalog tag."""
    relative = Path("packages/imu-error-model")
    project = tmp_path / relative
    shutil.copytree(project_root / relative, project, ignore=shutil.ignore_patterns(
        "build", "dist", "*.egg-info", "__pycache__", "tests",
    ))
    catalog = tmp_path / "packages/imu-catalog"
    catalog.mkdir()
    (catalog / "pyproject.toml").write_text(
        '[build-system]\nrequires = ["setuptools"]\nbuild-backend = "setuptools.build_meta"\n'
        '[project]\nname = "imu-catalog"\nversion = "3.0.0"\n', encoding="utf-8",
    )

    def git(*args: str) -> None:
        subprocess.run(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@example.org", "-c", "commit.gpgsign=false",
             "-c", "tag.gpgSign=false", *args], cwd=tmp_path, check=True, capture_output=True,
        )
    ####

    git("init", "--initial-branch=master")
    git("add", "packages")
    git("commit", "-m", "Simulator release")
    git("tag", "v1.2.3")
    assert release_project("v1.2.3", tmp_path, isolated=False) == relative
    git("commit", "--allow-empty", "-m", "Catalog release")
    git("tag", "imu-catalog-v3.0.0")
    assert release_project("imu-catalog-v3.0.0", tmp_path, isolated=False) == catalog.relative_to(tmp_path)
    version = project_wheel_metadata(project, isolated=False)["Version"]
    assert version.startswith("1.2.4.dev")
    for tag in ("v1.2.3", "v3.0.0", "imu-catalog-v1.2.3", "v" + version):
        with pytest.raises(ValueError):
            release_project(tag, tmp_path, isolated=False)
        ####
    ####
####
