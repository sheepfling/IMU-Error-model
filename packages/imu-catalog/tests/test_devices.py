from dataclasses import replace
from math import radians

import pytest
from numpy import eye, testing, zeros
from numpy.random import Generator, default_rng

from examples.noiseless_model import NoiselessModel
from imu_error_model import ImuConfig, ImuModelProtocol
from imu_catalog import (
    Catalog,
    Device,
    Estimate,
    ImuModelDescriptorProtocol,
    ImuModelFactoryProtocol,
    ImuParameterDescriptorProtocol,
    ImuPopulationProtocol,
    ImuProfileProviderProtocol,
    ScenarioParameter,
    catalog,
    list_example_profiles,
    load_example_profile,
    profile_scenario,
)
from imu_error_model.testing import verify_imu_model


def test_discovery_and_defaults() -> None:
    assert len(catalog) == len(list_example_profiles(None))
    assert "hg1700" in catalog.families()
    assert len(catalog.search(family="HG1700")) == 5
    assert {d.name for d in catalog.search(vendor="trimble", grade="industrial", active=False)} == {
        "trimble_gs510", "trimble_gs520", "trimble_ec520",
    }
    assert len(catalog.search(tag="proxy_estimate", family="trimble_earthworks")) == 2
    for device in catalog.values():
        assert device.resolve() == load_example_profile(device.name)
        assert device.sources() == device.resolve().metadata.sources
        assert device.describe()["output_rate"].default == 1 / device.resolve().sample_period_s
        assert isinstance(device.create(), ImuModelProtocol)
    ####
    assert catalog["adis16470"] is catalog["ADIS16470"]
    with pytest.raises(KeyError):
        catalog["missing"]
    ####
####


def test_estimates_keep_adis_default_and_evidence() -> None:
    device = catalog["ADIS16470"]
    assert device.profiles == ("nominal", "band_density", "random_walk")
    descriptions = device.compare_profiles()
    assert descriptions["nominal"]["arw"].default == pytest.approx(.34)
    assert descriptions["band_density"]["accel_noise"].default == pytest.approx(100)
    assert descriptions["band_density"]["gyro_noise"].default == pytest.approx(.008)
    assert descriptions["band_density"]["gyro_noise"].evidence == "assumed"
    assert not device.resolve("band_density").metadata.active
    assert device.resolve("band_density").config.gyroscope.white_noise_density == pytest.approx(radians(.008))
    assert device.resolve().config.gyroscope.white_noise_density == pytest.approx(radians(.34) / 60)
    assert not device.supports_sampling
    with pytest.raises(ValueError, match="no sensitivity"):
        device.sample(2, seed=0)
    ####
    with pytest.raises(ValueError, match="no profile"):
        device.create("stochastic", seed=2)
    ####
    with pytest.raises(ValueError, match="no sensitivity"):
        device.create(gyro_noise=.01)
    ####
####


def test_controls_and_comparison() -> None:
    device = catalog["trimble_gs520"]
    assert device.supports_sampling
    controls = device.parameters
    assert sum(p.adjustable for p in controls.values()) == 8
    assert controls["bandwidth"].default is None
    assert controls["bandwidth"].evidence == "unknown"
    assert controls["output_rate"].evidence == "reported"
    assert controls["gyro_range"].sources
    assert controls["gyro_range"].default == pytest.approx(250)
    assert controls["accel_range"].default == pytest.approx(20)
    assert catalog["trimble_gs510"].parameters["gyro_range"].evidence == "proxy"
    assert controls["arw"].dependencies == ("gyro_noise",)
    assert device.describe("pessimistic")["arw"].default == pytest.approx(1.8)
    assert device.describe("optimistic")["vrw"].default == pytest.approx(50e-6 * 9.80665 * 60)
    assert controls["gyro_noise"].distribution == "triangular"
    assert controls["gyro_noise"].minimum == .003
    assert controls["gyro_noise"].maximum == .03
    assert {row["accel_noise"].unit for row in catalog.compare("ADIS16470", device.name).values()} == {"µg/√Hz"}
    assert device.resolve("optimistic", gyro_noise=.015) == profile_scenario(
        device.name, preset="optimistic", values={"gyro_noise": .015},
    )
    with pytest.raises(ValueError, match="unknown scenario"):
        device.create(output_rate=500)
    ####
####


def test_device_and_sensor_randomness_are_separate() -> None:
    device = catalog["trimble_gs520"]
    population = device.sample(4, seed=42)
    assert population[:2] == device.sample(2, seed=42)
    assert len({p.config.model_dump_json() for p in population}) == 4
    for p in population:
        seed = int(p.metadata.revision.split("-")[-1])
        assert device.resolve("stochastic", seed=seed) == p
    ####
    with pytest.raises(ValueError, match="seed"):
        device.resolve("stochastic")
    ####
    with pytest.raises(ValueError, match="positive integer"):
        device.sample(0, seed=1)
    ####
    model = device.create("stochastic", seed=7, rng=default_rng(13))
    reference = profile_scenario(device.name, preset="sample", seed=7)
    assert device.factory is not None
    expected = device.factory(reference.config, default_rng(13))
    for t in [0, .01, .02]:
        out = model.measure(t, zeros(3), eye(3))
        truth = expected.measure(t, zeros(3), eye(3))
        testing.assert_array_equal(out.delta_v, truth.delta_v)
        testing.assert_array_equal(out.delta_theta, truth.delta_theta)
    ####
####


class ExternalProvider:
    def devices(self) -> tuple[Device, ...]:
        def build(config: ImuConfig, rng: Generator | None) -> NoiselessModel:
            assert config == estimate.profile.config
            return NoiselessModel()
        ####

        estimate = Estimate(load_example_profile("ideal"), "Independent reference")
        return (Device("external", {"nominal": estimate}, factory=build),)
    ####
####


def test_provider_isolation_and_structural_contracts() -> None:
    provider: ImuProfileProviderProtocol = ExternalProvider()
    assert isinstance(provider, ImuProfileProviderProtocol)
    extended = catalog.with_provider(provider)
    external = extended["external"]
    assert "external" not in catalog
    assert isinstance(external.create(), NoiselessModel)
    verify_imu_model(external.create)
    descriptor: ImuModelDescriptorProtocol = external
    parameter: ImuParameterDescriptorProtocol = descriptor.parameters["output_rate"]
    factory: ImuModelFactoryProtocol = external
    population: ImuPopulationProtocol = extended["trimble_gs520"]
    assert isinstance(parameter, ImuParameterDescriptorProtocol)
    assert isinstance(factory, ImuModelFactoryProtocol)
    assert isinstance(population, ImuPopulationProtocol)
    with pytest.raises(ValueError, match="duplicate device"):
        len(Catalog(provider, provider))
    ####
####


def test_local_estimates_and_control_validation() -> None:
    device = catalog["ADIS16470"]
    custom = device.with_estimate("trial", replace(device.estimates["nominal"], description="Local trial"))
    assert "trial" not in device.profiles
    assert custom.resolve("trial") == device.resolve()
    with pytest.raises(ValueError, match="duplicate estimate"):
        custom.with_estimate("trial", device.estimates["nominal"])
    ####
    with pytest.raises(ValueError, match="nominal must match"):
        Estimate(device.resolve(), "mismatch", controls=catalog["trimble_gs520"].estimates["nominal"].controls)
    ####
    with pytest.raises(ValueError, match="ordered anchors"):
        ScenarioParameter.model_validate(dict(field="both.scale_factor", unit="ppm", si_factor=1e-6, anchors=(4, 2, 1)))
    ####
####
