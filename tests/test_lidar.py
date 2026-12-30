"""Published component densities, assembly timing and independent fits."""

import csv
from math import hypot, radians, sqrt
from pathlib import Path

import numpy as np
import pytest

from examples.catalog_explorer import lidar_evidence
from imu_catalog import RelationshipKind, catalog
from imu_catalog.qualification import resolve_for_horizon


HERE = Path(__file__).resolve().parents[1] / "research/lidar"


def test_perception_evidence_scope() -> None:
    data = lidar_evidence()
    sources = data["sources"]
    assert len(sources) == 42
    assert sum(bool(s["sha256"]) for s in sources.values()) == 27
    assert sum(s["archive_replay_verified"] for s in sources.values()) == 10
    rows = [row for records in data["devices"].values() for row in records]
    assert len(rows) == 302
    assert all(row["source_id"] in sources for row in rows)
    assert sum(row["qualification"].startswith("actionable_") for row in rows) == 84
    assert len(data["assemblies"]) == 21
    assert len(set(data["assemblies"]) - data["models"].keys()) == 12
    assert set(data["models"].values()) == {d.name for d in catalog.search(tag="lidar_research")}
    assert len(catalog.search(tag="integrated_perception")) == 8
    assert sum(len(d.profiles) for d in catalog.search(tag="lidar_research")) == 19
    for model, name in data["models"].items():
        assert catalog.find(model=model) is catalog[name]
    ####
    assert len(data["points"]) == 789
    assert {(p["channel"], p["axis"]) for p in data["points"]} == {
        (sensor, axis) for sensor in ("accelerometer", "gyroscope") for axis in "XYZ"
    }
    for p in data["points"]:
        assert p["kind"] == "digitized_author_plot" and p["source_id"] in sources
        assert float(p["adev"]) > 0 and float(p["tau_s"]) > 0
    ####
####


@pytest.mark.parametrize("name,gyro,xy,z", [
    ("bmi085", .014, 105, 135), ("bmi088", .014, 160, 190),
    ("icm_40609_d", .0045, 100, 100), ("icm_20948", .015, 230, 230),
    ("iam_20680ht", .005, 135, 135), ("xsens_mti_630", .007, 60, 60),
])
def test_lidar_density_conventions(name: str, gyro: float, xy: float, z: float) -> None:
    row, = [p for p in catalog[name].offerings if p.profile == "nominal"]
    assert row.gyro_noise_deg_s_sqrt_hz is not None
    np.testing.assert_allclose(row.gyro_noise_deg_s_sqrt_hz, [gyro] * 3)
    assert row.accel_noise_ug_sqrt_hz is not None
    np.testing.assert_allclose(row.accel_noise_ug_sqrt_hz, [xy, xy, z])
    assert row.white_noise_only and not row.active
####


def test_assembly_identity_and_timing() -> None:
    for device in catalog.search(tag="integrated_perception"):
        relations = {r.kind: r.target for r in device.identity.relationships}
        chip = catalog[relations[RelationshipKind.USES_ESTIMATE]]
        if device.name == "livox_mid_360":
            assert RelationshipKind.INTEGRATES not in relations
        else:
            assert relations[RelationshipKind.INTEGRATES] == chip.name
        ####
        base = device.offerings[0]
        assert base.noise_evidence == "proxy"
        assert base.accel_noise_ug_sqrt_hz == chip.offerings[0].accel_noise_ug_sqrt_hz
        assert base.gyro_noise_deg_s_sqrt_hz == chip.offerings[0].gyro_noise_deg_s_sqrt_hz
        for label in device.profiles:
            cfg = device.resolve(label).config
            for axis in (cfg.accelerometer, cfg.gyroscope):
                assert axis.bias_std == axis.turn_on_bias_std == axis.flicker_bias_std == 0
                assert axis.bias_correlation_time is None and axis.quantization_step is None
                assert not axis.apply_clipping
            ####
            if device.name == "intel_realsense_l515":
                assert cfg.accelerometer.measurement_range == 4 * 9.80665
                assert cfg.gyroscope.measurement_range == radians(1000)
            else:
                assert cfg.accelerometer.measurement_range is cfg.gyroscope.measurement_range is None
            ####
        ####
    ####
    assert {r.output_hz for r in catalog["intel_realsense_l515"].offerings} == {100, 200, 400}
    assert {r.output_hz for r in catalog.offerings(manufacturer="Livox")} == {200}
    for device in catalog.search(manufacturer="Ouster"):
        assert device.offerings[0].output_hz == 100
        expected = "iam_20680ht" if "7.1" in device.identity.model_name else "icm_20948"
        assert {r.target for r in device.identity.relationships} == {expected}
    ####
####


def test_livox_reproduces_all_supplied_analytical_points() -> None:
    fits = {}
    for key in ("livox_avia", "livox_mid_360"):
        device = catalog[key]
        base, fit = device.offerings
        assert fit.profile == "m3dgr_experimental" and fit.noise_evidence == "reported"
        assert not fit.white_noise_only and base.white_noise_only
        assert "5fc892c" in str(fit.sources[0].url)
        fits[device.identity.model_name] = device.resolve(fit.profile).config
    ####
    with (HERE / "data/analytic_allan_curves.csv").open(encoding="utf-8") as stream:
        points = list(csv.DictReader(stream))
    ####
    assert len(points) == 1452
    for p in points:
        cfg = fits[p["device"]]
        channel = cfg.accelerometer if p["channel"] == "accel" else cfg.gyroscope
        i, tau = "XYZ".index(p["axis"]), float(p["tau_s"])
        assert channel.noise_covariance is not None
        white = sqrt(channel.noise_covariance[i][i] / tau)
        walk = np.asarray(channel.bias_random_walk_density)[i] * sqrt(tau / 3)
        assert (white, walk, hypot(white, walk)) == pytest.approx(
            tuple(float(p[k]) for k in ("white_adev", "rrw_adev", "adev")), rel=1e-12, abs=0
        )
    ####
####


@pytest.mark.parametrize("device", ["livox_avia", "livox_mid_360"])
def test_livox_reported_coefficients_do_not_qualify_time(device: str) -> None:
    for profile, message in (("nominal", "proxy"), ("m3dgr_experimental", "M3DGR")):
        result = resolve_for_horizon(device, profile, averaging_s=1, mode="research")
        assert not result.figure_ranges_s and any(message in note for note in result.limitations)
        assert result.profile.config == catalog[device].resolve(profile).config
        with pytest.raises(ValueError, match=message):
            resolve_for_horizon(device, profile, duration_s=7200, mode="strict")
        ####
    ####
####


def test_xsens_independent_figure_is_not_a_screened_fit() -> None:
    data = lidar_evidence()["study"]
    result = resolve_for_horizon("xsens_mti_630", averaging_s=7200, mode="research")
    assert sum("outside digitized range" in issue for issue in result.issues) == 2
    for sensor, channel, density in (("gyro", "gyroscope", .007), ("accel", "accelerometer", 60e-6 * 9.80665)):
        study = data[channel]
        lo, hi = result.figure_ranges_s[sensor]
        assert .1 < lo < .11 and 960 < hi < 966
        assert all(axis["first_s"] <= lo and axis["last_s"] >= hi for axis in study["axes"].values())
        for t, y in study["white"]:
            assert y == pytest.approx(density / sqrt(t))
        ####
        assert all(axis["median_ratios"][1] > 2 for axis in study["axes"].values())
    ####
    with pytest.raises(ValueError, match="no screened Allan"):
        resolve_for_horizon("xsens_mti_630", averaging_s=5, mode="strict")
    ####
####
