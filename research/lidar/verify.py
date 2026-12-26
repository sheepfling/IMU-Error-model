"""Verify the two supplied archives against the catalog without extracting files."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np

from imu_error_model import catalog

HERE = Path(__file__).parent


def verify(research: Path, provenance: Path) -> None:
    register = json.loads((HERE / "data/register.json").read_bytes())
    with ZipFile(research) as bundle, ZipFile(provenance) as originals:
        manifest = bundle.read("source_manifest.json")
        if manifest != originals.read("source_manifest.json"):
            raise ValueError("Source manifests disagree")
        ####
        sources = {row["source_id"]: row for row in json.loads(manifest)}
        if sources != register["sources"]:
            raise ValueError("Catalog source records differ from the supplied manifest")
        ####
        for source in sources.values():
            if source["sha256"]:
                data = originals.read("sources/" + source["filename"])
                if len(data) != source["bytes"] or sha256(data).hexdigest() != source["sha256"]:
                    raise ValueError(f"Source mismatch for {source['source_id']}")
                ####
            ####
        ####
        for path in [*(HERE / "data").glob("*.csv"), HERE / "data/dataset_leads.json"]:
            if bundle.read(path.name).decode().splitlines() != path.read_text(encoding="utf-8").splitlines():
                raise ValueError(f"Changed data in {path.name}")
            ####
        ####
        rows = []
        for name, records in register["devices"].items():
            for record in records:
                source = sources[record["source_id"]]
                rows.append(dict(
                    device=name, source_url=source["url"], source_sha256=source["sha256"],
                    revision=source["revision"], archive_url=source["archive_url"],
                    archive_replay_verified=source["archive_replay_verified"],
                ) | record)
            ####
        ####
        def inventory(items: list[dict]) -> Counter[str]:
            return Counter(json.dumps(row, sort_keys=True) for row in items)
        ####
        if inventory(rows) != inventory(json.loads(bundle.read("imu_parameter_evidence.json"))):
            raise ValueError("Evidence differs from the supplied rows")
        ####
        actionable = [row for row in rows if row["qualification"].startswith("actionable_")]
        if inventory(actionable) != inventory(json.loads(bundle.read("actionable_hardware_updates.json"))):
            raise ValueError("Actionable evidence mismatch")
        ####
        for candidate in json.loads(bundle.read("white_only_candidates.json")):
            row = catalog.find(model=candidate["device"]).offerings[0]
            np.testing.assert_allclose(np.radians(row.gyro_noise_deg_s_sqrt_hz),
                                       candidate["gyro_noise_density_xyz_rad_s_sqrt_hz"], rtol=1e-13)
            np.testing.assert_allclose(np.array(row.accel_noise_ug_sqrt_hz) * 9.80665e-6,
                                       candidate["accel_noise_density_xyz_m_s2_sqrt_hz"], rtol=1e-13)
        ####
        for fit in json.loads(bundle.read("experimental_profiles.json")):
            config = catalog.find(model=fit["device"]).resolve(fit["profile"]).config
            values = fit["white_and_bias_diffusion"]
            for key, axis in [("accel", config.accelerometer), ("gyro", config.gyroscope)]:
                n = [values[key + "_noise_density"][a] for a in "XYZ"]
                k = [values[key + "_bias_random_walk"][a] for a in "XYZ"]
                if axis.noise_covariance is None:
                    raise ValueError(f"Missing axis-specific fit for {fit['device']}")
                ####
                np.testing.assert_allclose(axis.noise_covariance, np.diag(np.square(n)), rtol=1e-13)
                np.testing.assert_allclose(axis.bias_random_walk_density, k, rtol=1e-13)
            ####
        ####
    ####
    print(f"Verified {len(rows)} records and {sum(bool(s['sha256']) for s in sources.values())} source files.")
####


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("research", type=Path)
    parser.add_argument("provenance", type=Path)
    args = parser.parse_args()
    verify(args.research, args.provenance)
####
