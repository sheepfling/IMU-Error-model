"""Exercise the runnable introduction of each user guide with an isolated namespace."""

from pathlib import Path

import pytest


@pytest.mark.parametrize("guide", ["README.md", "examples/imu_profiles/README.md", "docs/measurement-v1.md", "examples/imu_profiles/trimble.md"])
def test_first_python_example(guide: str) -> None:
    path = Path(__file__).resolve().parents[1] / guide
    code = path.read_text(encoding="utf-8").split("```python\n", 1)[1].split("```", 1)[0]
    exec(compile(code, guide, "exec"), {})
####
