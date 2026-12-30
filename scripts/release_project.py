"""Select a release using the version reported by the package build backend."""

from pathlib import Path
import sys
import tomllib

from build.util import project_wheel_metadata


def release_project(tag: str, root: Path, *, isolated: bool = True) -> Path:
    """Match the distribution tag to its build metadata, excluding local versions."""
    for manifest in sorted((root / "packages").glob("*/pyproject.toml")):
        name = tomllib.loads(manifest.read_text(encoding="utf-8"))["project"]["name"]
        prefix = "v" if name == "imu-error-model" else f"{name}-v"
        if name != manifest.parent.name or not tag.startswith(prefix) or "+" in tag:
            continue
        ####
        metadata = project_wheel_metadata(manifest.parent, isolated=isolated)
        if metadata["Name"] == name and tag == prefix + metadata["Version"]:
            return manifest.parent.relative_to(root)
        ####
    ####
    raise ValueError(f"No package version matches the release tag {tag!r}")
####


if __name__ == "__main__":
    print(f"PROJECT={release_project(sys.argv[1], Path(__file__).resolve().parents[1]).as_posix()}")
####
