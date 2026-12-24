"""Build a self-contained, offline Trimble sensitivity explorer."""

import json
from pathlib import Path

from imu_error_model import catalog
from imu_error_model.config import ProfileDocument


def build_page() -> str:
    """Use device descriptions, validated profile documents and seeded draws."""
    devices = catalog.search(family="trimble_earthworks")
    reference = devices[0]
    controls = reference.estimates["nominal"].controls
    documents = []
    descriptions = []
    for device in devices:
        estimate = device.estimates["nominal"]
        if estimate.controls != controls:
            raise ValueError("paired device sliders require identical family controls")
        ####
        profile = device.resolve()
        document = ProfileDocument(
            model_name=profile.model_name, sample_period_s=profile.sample_period_s, metadata=profile.metadata,
            accelerometer=profile.config.accelerometer, gyroscope=profile.config.gyroscope,
        )
        documents.append(document.model_dump(mode="json"))
        descriptions.append(estimate.description)
    ####
    draws: list[list[float]] = []
    for seed in range(64):
        config = reference.resolve("stochastic", seed=seed).config
        values: list[float] = []
        for control in controls.values():
            axis, field = control.field.split(".")
            channel = getattr(config, "accelerometer" if axis == "both" else axis)
            values.append(getattr(channel, field) / control.si_factor)
        ####
        draws.append(values)
    ####
    data = dict(profiles=documents, descriptions=descriptions,
                controls={k: v.model_dump() for k, v in controls.items()}, draws=draws)
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    return template.replace("/*CATALOG*/", json.dumps(data).replace("<", "\\u003c"))
####


if __name__ == "__main__":
    path = Path("artifacts/trimble.html")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(build_page(), encoding="utf-8")
    print(path.resolve())
####
