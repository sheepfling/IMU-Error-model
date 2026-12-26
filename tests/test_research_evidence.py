"""Distinguish supplied hardware evidence from calibrated model inputs."""

import json
from pathlib import Path

import numpy as np

from examples.catalog_explorer import research_notes
from imu_error_model import catalog


def test_register_scope() -> None:
    path = Path(__file__).resolve().parents[1] / "research/evidence/data/register.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert len(data["sources"]) == 47
    assert sum(bool(s["sha256"]) for s in data["sources"].values()) == 12
    assert sum(bool(s["archive_url"]) for s in data["sources"].values()) == 25
    assert not any(s["archive_replay_verified"] for s in data["sources"].values())
    assert sum(map(len, data["devices"].values())) == 1410
    pending = [name for name, key in data["matches"].items() if key is None]
    assert len(pending) == 11 and all(name.startswith("HG1700") for name in pending)
    notes = research_notes()["devices"]
    assert len(notes) == 55 and sum(map(len, notes.values())) == 1268
    cat = {r["parameter"]: r for r in notes["cat_5630598"]}
    assert cat["interface"]["value"] == "PWM"
    assert cat["gyro_range"]["value"] is None
    assert cat["simulation_gyro_range_proxy"]["evidence"] == "proxy"
    assert notes["sbg_pulse_40"] != notes["sbg_pulse_40_v2"]
####


def test_reviewed_gyro_coefficients() -> None:
    notes = research_notes()["devices"]
    for grade in "abc":
        for name, profiles in (
            (f"hg5700{grade}a01", ("nominal", "random_walk")),
            (f"hg1930{grade}a50", ("nominal", "standard")),
            (f"hg4930{grade}a51", ("nominal", "ten_year")),
        ):
            walks = [r["value"] for r in notes[name] if r["parameter"] == "gyro_ARW"]
            if name.startswith("hg5700"):
                walks = walks * 2
            ####
            for profile, expected in zip(profiles, walks, strict=True):
                axis = catalog[name].resolve(profile).config.gyroscope
                density = axis.white_noise_density
                if axis.noise_covariance is not None:
                    density = np.sqrt(np.diag(axis.noise_covariance))
                ####
                np.testing.assert_allclose(np.rad2deg(density) * 60, expected)
            ####
        ####
    ####
####
