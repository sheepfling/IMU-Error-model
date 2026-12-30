"""Unit conversion, admissible distributions and seeded device populations."""

from math import radians

import pytest
from numpy.random import default_rng

from imu_error_model import ImuModel
from imu_catalog import (
    AccelerometerCharacterization,
    AccelerometerOverrides,
    AccelerationNoiseEstimate,
    AccelerationNoiseUnit,
    AngularRateNoiseEstimate,
    AngularRateNoiseUnit,
    Bounds,
    Catalog,
    Characterization,
    Device,
    Estimate,
    Evidence,
    EvidenceKind,
    Fraction,
    FractionEstimate,
    FractionUnit,
    Gaussian,
    GyroscopeCharacterization,
    GyroscopeOverrides,
    ImuOverrides,
    Triangular,
    Uniform,
    load_noiseless_profile,
)
from imu_catalog.plugins import ProfileProvider, validate_catalog


def population() -> Device:
    """A teaching provider with a common gain and independent noise levels in engineering units."""
    profile = load_noiseless_profile()
    assumed = Evidence(kind=EvidenceKind.ASSUMED)
    scale = FractionEstimate(
        unit=FractionUnit.PPM, distribution=Gaussian(mean=500, std=10), evidence=assumed,
        exploration=Bounds(minimum=200, maximum=800),
    )
    model = Characterization(
        identity=profile.model_name,
        revision=profile.metadata.revision,
        description="Illustrative sensitivity experiment",
        provenance=profile.metadata,
        baseline=profile.config,
        shared_scale=True,
        accelerometer=AccelerometerCharacterization(
            white_noise_density=AccelerationNoiseEstimate(
                unit=AccelerationNoiseUnit.UG_ROOT_HZ,
                distribution=Uniform(minimum=40, maximum=60), evidence=assumed,
            ),
            scale_factor=scale,
        ),
        gyroscope=GyroscopeCharacterization(
            white_noise_density=AngularRateNoiseEstimate(
                unit=AngularRateNoiseUnit.DEG_PER_SEC_ROOT_HZ,
                distribution=Triangular(minimum=.01, mode=.02, maximum=.05), evidence=assumed,
            ),
            scale_factor=scale,
        ),
    )
    return Device("teaching", {"nominal": Estimate.from_characterization(profile, model)})
####


def test_population_is_replayable_and_separate_from_measurements() -> None:
    device = population()
    index = Catalog(ProfileProvider([device]))
    validate_catalog(index, website=True)
    law = device.default_characterization
    assert Characterization.model_validate_json(law.model_dump_json()) == law
    assert device.supports_sampling and device.capabilities.sampling
    assert index.offerings(requires_seed=True) == (device.offerings[-1],)
    assert device.resolve().config.accelerometer.white_noise_density == pytest.approx(50 * 9.80665e-6)
    assert device.resolve().config.gyroscope.white_noise_density == pytest.approx(radians(.02))
    assert device.parameters["scale"].adjustable
    assert device.hardware.output_rate.default == pytest.approx(1 / device.operating_modes[0].sample_period_s)
    samples = device.sample(8, seed=3)
    assert tuple(sample.config for sample in samples) == law.population(len(samples), seed=3)
    assert samples == device.sample(len(samples), seed=3)
    assert len({s.config.accelerometer.white_noise_density for s in samples}) > 1
    for sample in samples:
        a, g = sample.config.accelerometer, sample.config.gyroscope
        assert a.scale_factor == g.scale_factor
        assert 40 * 9.80665e-6 <= a.white_noise_density <= 60 * 9.80665e-6
        assert radians(.01) <= g.white_noise_density <= radians(.05)
    ####
    for noise_seed in (1, 2):
        sensor = device.create("stochastic", seed=8, rng=default_rng(noise_seed))
        assert isinstance(sensor, ImuModel) and sensor.config == law.sample(8)
    ####
    with pytest.raises(ValueError):
        device.resolve("stochastic")
    ####
    with pytest.raises(ValueError):
        device.resolve(seed=9)
    ####
    with pytest.raises(ValueError):
        device.sample(0, seed=4)
    ####
####


def test_overrides_are_bounded_and_keep_shared_draws_consistent() -> None:
    device = population()
    amount = Fraction(unit=FractionUnit.PERCENT, value=.03)
    accel = AccelerometerOverrides(scale_factor=amount)
    with pytest.raises(ValueError):
        device.resolve(overrides=ImuOverrides(accelerometer=accel))
    ####
    overrides = ImuOverrides(accelerometer=accel, gyroscope=GyroscopeOverrides(scale_factor=amount))
    config = device.resolve("stochastic", seed=41, overrides=overrides).config
    assert config.gyroscope.scale_factor == config.accelerometer.scale_factor == pytest.approx(.0003)
    expected = device.resolve("stochastic", seed=41).config
    assert config.gyroscope.white_noise_density == expected.gyroscope.white_noise_density
    assert config.accelerometer.white_noise_density == expected.accelerometer.white_noise_density
    high = device.default_characterization.realize(boundary=1)
    assert high.gyroscope.scale_factor == pytest.approx(800e-6)
    with pytest.raises(ValueError):
        device.default_characterization.realize(boundary=-1, seed=1)
    ####
####
