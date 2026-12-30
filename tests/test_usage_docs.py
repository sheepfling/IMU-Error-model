"""Exercise the runnable introduction of each user guide with an isolated namespace."""

import os
from pathlib import Path

import pytest


@pytest.mark.parametrize(
    "guide, block_number",
    [
        ("README.md", 1),
        ("README.md", 2),
        ("examples/imu_profiles/README.md", 1),
        ("docs/measurement-v1.md", 2),
        pytest.param(
            "docs/measurement-v1.md", 1,
            marks=pytest.mark.skipif(
                "IMU_ERROR_MODEL_EXPECTED_PACKAGE_ROOT" not in os.environ,
                reason="The package check installs the lab_ideal example entry point",
            ),
        ),
        ("examples/imu_profiles/trimble.md", 1),
        ("examples/imu_profiles/caterpillar.md", 1),
        ("examples/imu_profiles/analog-devices.md", 1),
        ("examples/imu_profiles/pulse.md", 1),
        ("examples/imu_profiles/honeywell.md", 1),
        ("docs/catalog.md", 1),
        ("docs/catalog.md", 2),
        ("docs/catalog.md", 3),
        ("docs/catalog.md", 4),
        ("docs/catalog.md", 5),
        ("docs/catalog.md", 6),
    ],
)
def test_python_example(guide: str, block_number: int) -> None:
    path = Path(__file__).resolve().parents[1] / guide
    code = path.read_text(encoding="utf-8").split("```python\n")[block_number].split("```", 1)[0]
    exec(compile(code, guide, "exec"), {})
####
