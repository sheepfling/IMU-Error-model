"""Build an offline catalog with reproducible profile downloads."""

from pathlib import Path

from pydantic import TypeAdapter

from imu_error_model import DeviceIdentity, ProfileOffering, catalog
from imu_error_model.config import ProfileDocument
from imu_error_model.quantities import Specification


class Entry(Specification):
    identity: DeviceIdentity
    offering: ProfileOffering
    document: ProfileDocument
    seed: int | None
    snapshots: tuple[str, ...]
####


def entries() -> list[Entry]:
    result = []
    for row in catalog.offerings():
        device = catalog[row.device]
        seed = 117 if row.requires_seed else None
        profile = device.resolve(row.profile, seed=seed)
        config = profile.config
        if config.output_scale_accelerometer != 1 or config.output_scale_gyroscope != 1:
            raise ValueError("Profile schema v1 cannot represent global output multipliers")
        ####
        document = ProfileDocument(
            model_name=profile.model_name, sample_period_s=profile.sample_period_s, metadata=profile.metadata,
            accelerometer=config.accelerometer, gyroscope=config.gyroscope,
        )
        result.append(Entry(identity=device.identity, offering=row, document=document, seed=seed,
                            snapshots=tuple(str(s.snapshot_url) for s in row.sources if s.snapshot_url)))
    ####
    return result
####


def build_page() -> str:
    payload = TypeAdapter(list[Entry]).dump_json(entries()).decode().replace("<", "\\u003c")
    return Path(__file__).with_suffix(".html").read_text(encoding="utf-8").replace("/*DATA*/", payload)
####


if __name__ == "__main__":
    path = Path("artifacts/catalog.html")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(build_page(), encoding="utf-8")
    print(path.resolve())
####
