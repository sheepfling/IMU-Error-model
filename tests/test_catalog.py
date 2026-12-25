import base64
import gzip
import json
from math import radians

import pytest

from examples.trimble_catalog import build_page
from imu_error_model import (
    catalog, list_example_profiles, load_example_profile, profile_families, profile_scenario, scenario_parameters,
)


def test_family_discovery_and_research_isolation() -> None:
    families = profile_families()
    assert sorted(name for members in families.values() for name in members) == list(list_example_profiles(None))
    assert len(families["hg1700"]) == 5
    assert set(families["trimble_earthworks"]) == {
        f"research/trimble_{model}.yaml" for model in ("gs520", "gs510", "ec520")
    }
    assert all("trimble" not in name for name in list_example_profiles())
    assert not scenario_parameters("hg1700")
####


@pytest.mark.parametrize("model", ["gs510", "gs520", "ec520"])
def test_nominal_matches_documents_and_preserves_proxy_limits(model: str) -> None:
    name = "trimble_" + model
    base = load_example_profile(name)
    scenario = profile_scenario(name)
    assert base.config == scenario.config
    assert not base.metadata.active
    assert base.sample_period_s == 0.01
    assert ("proxy_estimate" in base.metadata.tags) == (model != "gs520")
    for channel in ("accelerometer", "gyroscope"):
        axis = getattr(base.config, channel)
        assert axis.apply_clipping == (model == "gs520")
        assert axis.quantization_step is None
        assert axis.measurement_range == (196.133 if channel == "accelerometer" else radians(250))
    ####
####


def test_seeded_draw_and_override_preserve_other_parameters() -> None:
    first = profile_scenario("trimble_gs520", preset="sample", seed=17)
    assert first == profile_scenario("trimble_gs520", preset="sample", seed=17)
    assert first.config != profile_scenario("trimble_gs520", preset="sample", seed=18).config
    other = profile_scenario("trimble_gs510", preset="sample", seed=17, values={"gyro_noise": 0.025})
    assert other.config.gyroscope.white_noise_density == pytest.approx(radians(.025))
    assert first.config.accelerometer.bias_std == other.config.accelerometer.bias_std
    assert first.config.gyroscope.bias_correlation_time == other.config.accelerometer.bias_correlation_time
    assert first.config.gyroscope.scale_factor == other.config.accelerometer.scale_factor
    assert load_example_profile("trimble_gs520").metadata.revision == "notional-v1"
####


def test_display_units_and_constraints() -> None:
    low = profile_scenario("trimble_gs520", preset="optimistic").config
    high = profile_scenario("trimble_gs520", preset="pessimistic").config
    assert low.accelerometer.white_noise_density == pytest.approx(50e-6 * 9.80665)
    assert high.gyroscope.bias_std == pytest.approx(radians(100) / 3600)
    assert high.accelerometer.turn_on_bias_std == pytest.approx(.03 * 9.80665)
    assert low.gyroscope.scale_factor == pytest.approx(.0002)
    with pytest.raises(ValueError, match="seed"):
        profile_scenario("trimble_gs520", preset="sample")
    ####
    with pytest.raises(ValueError, match="no sensitivity"):
        profile_scenario("ADIS16470")
    ####
    for overrides in ({"gyro_noise": .04}, {"scale": float("nan")}, {"range": 1.0}):
        with pytest.raises(ValueError):
            profile_scenario("trimble_gs520", values=overrides)
        ####
    ####
####


def test_explorer_embeds_validated_family() -> None:
    page = build_page()
    assert 'data-start="/device/trimble_gs520"' in page
    encoded = page.split("atob('", 1)[1].split("'", 1)[0]
    devices = json.loads(gzip.decompress(base64.b64decode(encoded)))["devices"]
    for device in devices:
        for profile in device["profiles"]:
            for channel, values in profile["channels"].items():
                sensor, axis = channel.split()
                keys = ("arw", "gyro_noise") if sensor == "Gyro" else ("vrw", "accel_noise")
                for key, metric in zip(keys, ("walk", "density"), strict=True):
                    params = profile["parameters"]
                    component = key + "_" + axis.lower()
                    name = component if component in params else key
                    assert params[name]["default"] == pytest.approx(values[metric], rel=1e-12, abs=1e-14)
                ####
            ####
        ####
    ####
    models = {d["identity"]["model_name"] for d in devices if d["controls"] and len(d["seeds_si"]) == 64}
    assert all(load_example_profile(name).model_name in models for name in profile_families()["trimble_earthworks"])
    assert all(part.model_name in models for part in (catalog[name].resolve() for name in catalog if name.startswith("cat_")))
####


@pytest.mark.parametrize("part", ["563-0598", "596-7347", "670-0535", "333-8538", "433-6936"])
def test_cat_sensitivity_study(part: str) -> None:
    device = catalog.find(part_number=part, issuer="Cat")
    base = device.resolve()
    assert base.metadata.family == device.name == "cat_" + part.replace("-", "")
    assert device.identity.manufacturer is None
    assert not base.metadata.active and "proxy_estimate" in base.metadata.tags
    assert device.name + ".yaml" not in list_example_profiles()
    assert device.hardware.output_rate.evidence == "proxy"
    assert device.parameters["gyro_noise"].evidence == "assumed"
    assert device.parameters["bandwidth"].default is None
    assert device.identity.relationships[0].target == "trimble_gs520"
    assert scenario_parameters(device.name) == scenario_parameters("trimble_earthworks")
    for preset in ("optimistic", "nominal", "pessimistic", "stochastic"):
        seed = 17 if preset == "stochastic" else None
        scenario = device.resolve(preset, seed=seed)
        assert scenario.config == catalog["trimble_gs510"].resolve(preset, seed=seed).config
        assert not scenario.metadata.active
        for axis in (scenario.config.accelerometer, scenario.config.gyroscope):
            assert not axis.apply_clipping and axis.quantization_step is None
        ####
    ####
    assert profile_scenario(device.name, preset="sample", seed=17).config == device.resolve("stochastic", seed=17).config
####


def test_cross_reference_and_debug_browsing() -> None:
    sensor = catalog.find(model="GS420")
    assert sensor is catalog.find(part_number="433-6936", issuer="Cat")
    assert sensor is catalog.find(part_number="84420-10-625", issuer="Trimble")
    assert sensor.identity.part_numbers[1].evidence.kind == "reported"
    assert {device.name for device in catalog.debug_devices()} == {"ideal", "human", "iphone_like", "iphone_xr"}
####
