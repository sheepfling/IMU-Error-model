"""Select exactly one release by matching the tag and declared project version."""

from pathlib import Path
import sys
import tomllib


def release_project(tag: str, root: Path) -> Path:
    for manifest in sorted((root / "packages").glob("*/pyproject.toml")):
        project = tomllib.loads(manifest.read_text(encoding="utf-8"))["project"]
        name = project["name"]
        prefix = "v" if name == "imu-error-model" else f"{name}-v"
        if tag == prefix + project["version"] and name == manifest.parent.name:
            return manifest.parent.relative_to(root)
        ####
    ####
    raise ValueError(f"No package version matches the release tag {tag!r}")
####


if __name__ == "__main__":
    print(f"PROJECT={release_project(sys.argv[1], Path(__file__).resolve().parents[1]).as_posix()}")
####
