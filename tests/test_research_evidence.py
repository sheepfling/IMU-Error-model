"""Distinguish supplied hardware evidence from calibrated model inputs."""

import json
from pathlib import Path

import numpy as np

from examples.catalog_explorer import research_notes
from imu_error_model import catalog
from research.intake import read_register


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


def test_original_register_and_independent_replay_checks() -> None:
    register = read_register("evidence.register")
    captures = {k: s.catalog_capture for k, s in register.sources.items() if s.catalog_capture}
    assert len(captures) == 9
    assert all(not register.sources[k].archive_replay_verified for k in captures)
    assert {k for k, c in captures.items() if register.sources[k].sha256 == c.sha256} == {"gs520", "h4930m"}
    assert sum(register.sources[k].sha256 is None for k in captures) == 6
    notes = research_notes()["sources"]
    assert notes["s80"]["sha256"] != notes["s80"]["catalog_capture"]["sha256"]
    assert "v1.2" in notes["s80"]["catalog_capture"]["edition"]
    assert notes["h5700"]["sha256"] is None
    assert notes["h5700"]["catalog_capture"]["url"] == notes["h5700"]["archive_url"]
####


def test_honeywell_grade_inputs_preserve_selected_edition_and_processes() -> None:
    notes = research_notes()["devices"]
    for source in ("h5700", "h1125"):
        for grade in "abc":
            name = f"hg{source[1:]}{grade}a01"
            values = {
                r["parameter"]: r["normalized"]["value"]
                for r in notes[name] if r["source_id"] == source and "value" in r["normalized"]
            }
            for profile in (("nominal", "random_walk") if source == "h5700" else ("nominal",)):
                config = catalog[name].resolve(profile).config
                for key, axis, walk, tau in (
                    ("gyro", config.gyroscope, "gyro_ARW", 300),
                    ("accel", config.accelerometer, "accel_VRW", 250),
                ):
                    np.testing.assert_allclose(axis.white_noise_density, values[walk])
                    if source == "h5700" and profile == "nominal":
                        np.testing.assert_allclose(axis.turn_on_bias_std, values[key + "_bias_repeatability"])
                        np.testing.assert_allclose(axis.bias_std, values[key + "_bias_instability"])
                        assert axis.bias_correlation_time == tau
                    else:
                        assert axis.bias_std == 0 and axis.bias_correlation_time is None
                    ####
                ####
            ####
        ####
    ####
####
