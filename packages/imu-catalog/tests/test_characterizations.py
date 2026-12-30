import json
from math import radians

import pytest
from numpy.random import default_rng
from pydantic import ValidationError

from imu_catalog import (
    AccelerationNoise, AccelerationNoiseUnit, AngularRateNoise, AngularRateNoiseEstimate, AngularRateNoiseUnit,
    Bounds, CatalogManifest, Characterization, Device, Estimate, Evidence, EvidenceKind, Fixed, FractionEstimate, FractionUnit,
    Gaussian, GyroscopeCharacterization, GyroscopeOverrides, ImuOverrides, Triangular, Uniform, Unknown, catalog,
)
from imu_catalog.catalogs.specifications import packaged_manifest


def test_every_characterization_round_trips_and_preserves_baseline() -> None:
    for device in catalog.values():
        for estimate in device.estimates.values():
            c = estimate.characterization
            assert c.nominal() == estimate.profile.config
            assert Characterization.model_validate_json(c.model_dump_json()) == c
        ####
    ####
    family = catalog.family("TRIMBLE_EARTHWORKS")
    assert len(family.devices) == 3
    assert family.envelope is not None
    assert family.envelope.gyro_noise == catalog["trimble_gs520"].default_characterization.gyroscope.white_noise_density
    assert catalog.family("hg1700").envelope is None
    assert not catalog["ADIS16470"].capabilities.sampling
    assert len(catalog["ADIS16470"].characterizations) == 3
####


def test_unknowns_and_proxies_are_distinct_from_zero() -> None:
    gs510 = catalog["trimble_gs510"]
    assert gs510.identity.family == "trimble_earthworks"
    assert not gs510.operating_modes[0].gyro_clipping
    assert gs510.hardware.gyroscope_range.evidence == "proxy"
    c = gs510.default_characterization
    assert c.gyroscope.measurement_range is not None
    assert c.gyroscope.measurement_range.evidence.kind == EvidenceKind.PROXY
    assert c.accelerometer.thermal is not None
    assert c.accelerometer.thermal.evidence.kind == EvidenceKind.UNKNOWN
    assert c.gyroscope.misalignment_std is not None
    assert isinstance(c.gyroscope.misalignment_std.distribution, Unknown)
    assert c.gyroscope.misalignment_std.nominal is None
    assert c.nominal().gyroscope.misalignment_std == 0
    assert c.gyroscope.quantization_step is not None
    assert c.gyroscope.quantization_step.nominal is None
    assert c.nominal().gyroscope.quantization_step is None
    assert isinstance(catalog["ideal"].default_characterization.gyroscope.white_noise_density.distribution, Fixed)
####


def test_units_and_independent_random_streams() -> None:
    device = catalog["trimble_gs520"]
    c = device.default_characterization
    override = ImuOverrides(gyroscope=GyroscopeOverrides(
        white_noise_density=AngularRateNoise(value=.015, unit=AngularRateNoiseUnit.DEG_PER_SEC_ROOT_HZ),
    ))
    si = ImuOverrides(gyroscope=GyroscopeOverrides(
        white_noise_density=AngularRateNoise(value=radians(.015), unit=AngularRateNoiseUnit.SI),
    ))
    assert c.realize(overrides=override) == c.realize(overrides=si)
    assert c.realize(overrides=override) == device.resolve(gyro_noise=.015).config
    assert c.sample(7, overrides=override) == device.resolve("stochastic", seed=7, gyro_noise=.015).config
    assert c.population(3, seed=7) == tuple(d.config for d in device.sample(3, seed=7))
    assert c.sample(7).accelerometer == c.sample(7, overrides=override).accelerometer
    assert device.create(overrides=si)
    with pytest.raises(ValueError, match="choose typed"):
        device.create(overrides=si, gyro_noise=.01)
    ####
    with pytest.raises(ValueError, match="between"):
        c.realize(overrides=ImuOverrides(gyroscope=GyroscopeOverrides(
            white_noise_density=AngularRateNoise(value=.04, unit=AngularRateNoiseUnit.DEG_PER_SEC_ROOT_HZ),
        )))
    ####
    wrong = AccelerationNoise(value=100, unit=AccelerationNoiseUnit.UG_ROOT_HZ)
    with pytest.raises(ValidationError):
        GyroscopeOverrides.model_validate(dict(white_noise_density=wrong))
    ####
    with pytest.raises(ValidationError):
        ImuOverrides.model_validate({"gyroscope": {"white_noise_densitty": {"value": .01, "unit": "°/s/√Hz"}}})
    ####
####


def test_manifest_schema_and_malformed_inputs() -> None:
    manifest = packaged_manifest()
    assert CatalogManifest.model_validate_json(manifest.model_dump_json()) == manifest
    assert "discriminator" in json.dumps(CatalogManifest.model_json_schema())
    for key, value in (("unit", "µg/√Hz"), ("distribution", {"kind": "invented"}), ("si_factor", 2)):
        raw = manifest.model_dump(mode="json")
        raw["envelopes"]["trimble_earthworks"]["gyro_noise"][key] = value
        with pytest.raises(ValidationError):
            CatalogManifest.model_validate(raw)
        ####
    ####
    with pytest.raises(ValidationError):
        Gaussian(mean=1, std=0)
    ####
    with pytest.raises(ValidationError):
        Triangular(minimum=0, mode=4, maximum=1)
    ####
    with pytest.raises(ValidationError):
        Uniform(minimum=1, maximum=1)
    ####
    with pytest.raises(ValidationError):
        Fixed(value=float("nan"))
    ####
####


def test_slider_range_does_not_define_a_probability_law() -> None:
    evidence = Evidence(kind=EvidenceKind.ASSUMED)
    fixed = FractionEstimate(unit=FractionUnit.PPM, distribution=Fixed(value=10), evidence=evidence,
                             exploration=Bounds(minimum=-30, maximum=30))
    assert fixed.draw(default_rng(42)) == 10
    uniform = FractionEstimate(unit=FractionUnit.PPM, distribution=Uniform(minimum=1, maximum=3), evidence=evidence)
    assert uniform.exploration is None and uniform.nominal == 2
    assert uniform.draw(default_rng(2)) == default_rng(2).uniform(1, 3)
    normal = FractionEstimate(unit=FractionUnit.PPM, distribution=Gaussian(mean=0, std=1), evidence=evidence)
    assert normal.draw(default_rng(7)) == default_rng(7).normal()
    with pytest.raises(ValidationError, match="unknown evidence"):
        FractionEstimate(unit=FractionUnit.PPM, distribution=Unknown(), evidence=evidence)
    ####
    for invalid in (Uniform(minimum=-1, maximum=1), Gaussian(mean=1, std=.1)):
        with pytest.raises(ValidationError):
            GyroscopeCharacterization(white_noise_density=AngularRateNoiseEstimate(
                unit=AngularRateNoiseUnit.SI, distribution=invalid, evidence=evidence,
            ))
        ####
    ####
####


def test_provider_can_publish_an_independent_typed_distribution() -> None:
    original = catalog["ADIS16470"]
    base = original.default_characterization
    law = FractionEstimate(unit=FractionUnit.PPM, distribution=Gaussian(mean=1000, std=10),
                           evidence=Evidence(kind=EvidenceKind.ASSUMED))
    # Revalidate the entire serialized document, as a third-party provider would.
    data = base.model_dump()
    data["accelerometer"]["scale_factor"] = law
    trial = Characterization.model_validate(data)
    estimate = Estimate.from_characterization(original.resolve(), trial)
    lab = Device("lab", {"nominal": estimate})
    assert lab.supports_sampling
    assert lab.profiles == ("nominal", "stochastic")
    assert lab.resolve("stochastic", seed=9).config == trial.sample(9)
    assert lab.sample(2, seed=7)[0].config != lab.sample(2, seed=7)[1].config
    assert not original.supports_sampling
####
