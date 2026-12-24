"""Build a self-contained, offline Trimble sensitivity explorer."""

import json
from pathlib import Path

from imu_error_model import RelationshipKind, catalog
from imu_error_model.config import ProfileDocument


def build_page() -> str:
    """Use device descriptions, validated profile documents and seeded draws."""
    reference = catalog["trimble_gs520"]
    devices = [reference] + [
        device for device in catalog.devices()
        if any(link.target == reference.name and link.kind == RelationshipKind.USES_ESTIMATE
               for link in device.identity.relationships)
    ]
    controls = reference.estimates["nominal"].controls
    if controls is None:
        raise ValueError("expected a paired sensitivity envelope")
    ####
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
    draws = [controls.display_values(reference.default_characterization.sample(seed)) for seed in range(64)]
    data = dict(profiles=documents, descriptions=descriptions,
                controls={k: v.model_dump() for k, v in controls.sliders().items()}, draws=draws)
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    return template.replace("/*CATALOG*/", json.dumps(data).replace("<", "\\u003c"))
####


if __name__ == "__main__":
    path = Path("artifacts/trimble.html")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(build_page(), encoding="utf-8")
    print(path.resolve())
####
