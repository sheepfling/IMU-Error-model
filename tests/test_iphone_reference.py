"""Study coefficients, profile isolation and analytical curves for the iPhone family."""

import json
from pathlib import Path

import numpy as np

from examples.catalog_allan import predictions
from imu_error_model import catalog


def test_phone_studies_are_separate() -> None:
    source = Path(__file__).resolve().parents[1] / "research/evidence/data/iphone.json"
    evidence = json.loads(source.read_text(encoding="utf-8"))["devices"]
    assert {k: len(v) for k, v in evidence.items()} == {
        "Apple iPhone XR": 58,
        "Apple iPhone 13 Pro": 17,
        "Apple iPhone 4": 48,
    }
    xr = catalog.find(model="Apple iPhone XR")
    assert xr.name == "iphone_xr" and xr not in catalog.debug_devices()
    family = catalog.manufacturer("Apple").family("iPhone")
    assert family == catalog.family("iphone")
    devices = catalog.search(manufacturer="Apple", family="iphone")
    assert family.devices == tuple(device.identity for device in devices)
    assert {device.identity.model_name for device in devices} == {"iPhone XR", "iPhone 4", "iPhone 13 Pro"}
    assert xr.presentation.family_name == "iPhone"
    assert xr.profiles == ("nominal", "bias_walk")
    assert xr.parameters["output_rate"].evidence == "assumed"
    assert xr.parameters["gyro_noise_z"].evidence == "reported"
    base, candidate = (xr.resolve(label).config for label in xr.profiles)
    curves, _ = predictions(candidate, 0.01)
    tau = np.asarray(curves.tau)
    for name, short, factor in [("accelerometer", "Accel", 1), ("gyroscope", "Gyro", 180 / np.pi)]:
        white, joint = getattr(base, name), getattr(candidate, name)
        assert white.bias_random_walk_density == 0
        assert white == joint.model_copy(update={"bias_random_walk_density": 0.0})
        assert joint.bias_std == joint.turn_on_bias_std == joint.flicker_bias_std == 0
        assert joint.measurement_range is None and not joint.apply_clipping
        assert joint.bias_correlation_time is None and joint.quantization_step is None
        for i, axis in enumerate("XYZ"):
            terms = {r["parameter"]: r["value"] for r in evidence["Apple iPhone XR"] if r["axis"] == axis}
            n = terms[short.lower() + "_white_noise_density"]
            k = terms[short.lower() + "_rate_random_walk_coefficient"]
            assert joint.bias_random_walk_density[i] == k
            np.testing.assert_allclose(joint.noise_covariance[i][i], n**2, rtol=1e-14)
            key = f"{short} {axis}"
            assert set(curves.components[key]) == {"White model", "Rate random walk"}
            np.testing.assert_allclose(curves.values[key], factor * np.sqrt(n**2 / tau + k**2 * tau / 3))
        ####
    ####
####




def test_historical_phone_uses_figure_2_at_one_second() -> None:
    device = catalog.find(model="Apple iPhone 4")
    assert device.profiles == ("nominal",)
    profile = device.resolve()
    assert profile.sample_period_s == 0.01
    curves, _ = predictions(profile.config, profile.sample_period_s)
    for key, rates in (("Accel", [5.7, 6.1, 7.7]), ("Gyro", [94.2, 106.3, 123.1])):
        for axis, rate in zip("XYZ", rates, strict=True):
            values = np.asarray(curves.values[f"{key} {axis}"])
            np.testing.assert_allclose(values * np.sqrt(curves.tau) * 3600, rate)
        ####
    ####
####




def test_lago_kalibr_scalar_interpretation() -> None:
    device = catalog.find(model="Apple iPhone 13 Pro")
    assert device.profiles == ("nominal", "bias_walk")
    base, walk = (device.resolve(label).config for label in device.profiles)
    for name, n, k in [("accelerometer", 8.705e-4, 2.64e-4), ("gyroscope", 1.439e-4, 4.03e-6)]:
        axis = getattr(base, name)
        np.testing.assert_allclose(axis.noise_covariance, np.eye(3) * n**2)
        assert axis.bias_random_walk_density == 0
        assert getattr(walk, name) == axis.model_copy(update={"bias_random_walk_density": (k,) * 3})
    ####
####




def test_phone_models_have_no_assumed_calibration_or_clipping() -> None:
    for device in catalog.search(manufacturer="Apple"):
        for label in device.profiles:
            profile = device.resolve(label)
            assert profile.sample_period_s == 0.01
            assert not profile.metadata.active
            for axis in (profile.config.accelerometer, profile.config.gyroscope):
                assert axis.measurement_range is None and not axis.apply_clipping
                assert axis.quantization_step is None and axis.bias_correlation_time is None
                assert axis.bias_std == axis.turn_on_bias_std == axis.flicker_bias_std == 0
            ####
        ####
    ####
####




def test_phone_replays_match_every_exported_study() -> None:
    path = Path(__file__).resolve().parents[1] / "research/evidence/data/iphone.json"
    register = json.loads(path.read_text(encoding="utf-8"))
    for name, timestamp in [
        ("iphone_4", "20261225210252"),
        ("iphone_13_pro", "20261225210259"),
        ("iphone_xr", "20261225210310"),
    ]:
        device = catalog[name]
        rows = register["devices"]["Apple " + device.identity.model_name]
        source_id, = {row["source_id"] for row in rows}
        study = register["sources"][source_id]
        assert study["archive_replay_verified"]
        for profile in device.profiles:
            source, = device.resolve(profile).metadata.sources
            replay = f"https://web.archive.org/web/{timestamp}/{source.url}"
            assert str(source.snapshot_url) == study["archive_url"] == replay
            assert source.wayback_history in map(str, source.archive_urls)
        ####
    ####
####
