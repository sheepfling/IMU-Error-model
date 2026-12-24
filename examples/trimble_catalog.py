"""Build a self-contained, offline Trimble sensitivity explorer."""

import json
from pathlib import Path

import yaml

from imu_error_model import profile_families, profile_scenario, read_example_profile, scenario_parameters


def build_page() -> str:
    """Embed profile documents, units and seeded draws from the package."""
    family = "trimble_earthworks"
    names = profile_families()[family]
    controls = scenario_parameters(family)
    documents = [yaml.safe_load(read_example_profile(name)) for name in names]
    draws: list[list[float]] = []
    for seed in range(64):
        config = profile_scenario(names[0], preset="sample", seed=seed).config
        values: list[float] = []
        for control in controls.values():
            axis, field = control.field.split(".")
            channel = getattr(config, "accelerometer" if axis == "both" else axis)
            values.append(getattr(channel, field) / control.si_factor)
        ####
        draws.append(values)
    ####
    data = dict(profiles=documents, controls={k: v.model_dump() for k, v in controls.items()}, draws=draws)
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    return template.replace("/*CATALOG*/", json.dumps(data).replace("<", "\\u003c"))
####


if __name__ == "__main__":
    path = Path("artifacts/trimble.html")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(build_page(), encoding="utf-8")
    print(path.resolve())
####
