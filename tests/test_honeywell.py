"""Honeywell grade identity, table conditions and published-unit conversions."""

from math import degrees, sqrt

import pytest

from imu_error_model import PerformanceCondition, catalog


def test_honeywell_grades() -> None:
    for model, count in (("HG1120", 3), ("HG1125", 3), ("HG1930", 3), ("HG4930", 12)):
        assert len(catalog.search(model=model)) == count
        with pytest.raises(ValueError, match="ambiguous"):
            catalog.find(model=model)
        ####
    ####
    assert catalog.find(part_number="68901125-CA01").name == "hg1125ca01"
    assert catalog.find(part_number="68904930-AB50").name == "hg4930ab50"
    assert len(catalog.search(model="HG4930 S-Class")) == 3
####


@pytest.mark.parametrize("device_name", [
    d.name for d in catalog.search(manufacturer="Honeywell", tag="white_noise_only")
])
def test_walks_by_condition(device_name: str) -> None:
    device = catalog[device_name]
    assert device.published == device.estimates["nominal"].published
    for label, estimate in device.estimates.items():
        profile = device.resolve(label)
        spec = estimate.published
        assert spec and spec.source and spec.original
        assert spec.source.url == profile.metadata.sources[0].url
        assert spec.source.revision in profile.metadata.revision
        assert not profile.metadata.active and not device.supports_sampling
        a, g = profile.config.accelerometer, profile.config.gyroscope
        assert a.bias_std == g.bias_std == a.turn_on_bias_std == g.turn_on_bias_std == 0
        assert not a.apply_clipping and not g.apply_clipping
        assert a.white_noise_density * 60 == pytest.approx(spec.vrw_m_s_sqrt_h[0])
        if g.noise_covariance is None:
            arw = [degrees(g.white_noise_density) * 60] * 3
        else:
            arw = [degrees(sqrt(g.noise_covariance[i][i])) * 60 for i in range(3)]
        ####
        assert arw == pytest.approx(spec.arw_deg_sqrt_h)
        assert spec.accel_stability_ug[0] == pytest.approx(spec.original.accel_stability_mg * 1000)
    ####
####


def test_hg1120_conditions() -> None:
    device = catalog["HG1120CA50"]
    room = device.published
    full = device.estimates["full_temperature"].published
    assert room and room.original and room.original.condition == PerformanceCondition.ROOM_TEMPERATURE
    assert full and full.original and full.original.condition == PerformanceCondition.FULL_TEMPERATURE
    assert (room.gyro_stability_deg_h[0], full.gyro_stability_deg_h[0]) == (10, 38)
    assert (room.accel_repeatability_ug, full.accel_repeatability_ug) == (5000, 8000)
    assert device.describe("full_temperature")["arw"].default == pytest.approx(.6)
####


def test_imperial_walks_and_hg1930_tables() -> None:
    micro = catalog["HG1125AA01"].published
    assert micro and micro.original and micro.original.vrw_unit == "ft/s/√h"
    assert micro.original.vrw == .30 and micro.vrw_m_s_sqrt_h[0] == pytest.approx(.09144)
    assert micro.package and micro.package.mass_upper_bound
    device = catalog["HG1930CA50"]
    spec = device.published
    assert spec and spec.original and spec.original.walk_statistic == "maximum"
    assert spec.gyro_stability_deg_h[0] == .25 and spec.accel_repeatability_ug == 500
    assert spec.vrw_m_s_sqrt_h[0] == pytest.approx(.03048)
    assert device.hardware.accelerometer_range.default is None
    assert device.describe("standard")["arw_x"].default == pytest.approx(.125)
    assert device.describe("standard")["arw_z"].default == pytest.approx(.09)
####


def test_hg4930_lifetime_and_bandwidth() -> None:
    device = catalog["HG4930CN04"]
    assert device.resolve().sample_period_s == 1 / 400
    assert device.published and device.published.gyro_bandwidth_hz == (180,) * 3
    aged = device.estimates["ten_year"].published
    assert aged and aged.original and aged.original.calibration
    assert aged.original.calibration.gyro_misalignment_urad == 500
    assert aged.gyro_repeatability_deg_h == pytest.approx((20,) * 3)
    stabilized = catalog["HG4930CS36"]
    assert stabilized.published and stabilized.published.accel_bandwidth_hz == 225
    assert stabilized.resolve().sample_period_s == 1 / 3600
####
