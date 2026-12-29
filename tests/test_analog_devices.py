"""Check orderable variants and dimensional conversions in the ADI study."""

from math import degrees, sqrt

import pytest

from imu_error_model import AxisConfig
from imu_catalog import catalog


def densities(channel: AxisConfig) -> tuple[float, ...]:
    matrix = channel.noise_covariance
    if matrix is None:
        return (channel.white_noise_density,) * 3
    ####
    assert all(matrix[i][j] == 0 for i in range(3) for j in range(3) if i != j)
    return tuple(sqrt(matrix[i][i]) for i in range(3))
####


def test_adis_families_and_suffixes() -> None:
    maker = catalog.manufacturer("ADI")
    assert len(maker.family("adis1647x").devices) == 7
    assert len(maker.family("adis165xx").devices) == 13
    with pytest.raises(ValueError, match="ambiguous"):
        catalog.find(model="ADIS16507")
    ####
    assert len(catalog.search(model="ADIS16507")) == 3
    for name, expected in (("ADIS16475", [125, 500, 2000]), ("ADIS16477", [125, 500, 2000]),
                           ("ADIS16505", [125, 500, 2000]), ("ADIS16507", [125, 500, 2000]),
                           ("ADIS16575", [450]), ("ADIS16576", [450, 2000]), ("ADIS16577", [450, 2000])):
        assert [d.hardware.gyroscope_range.default for d in catalog.search(model=name)] == pytest.approx(expected)
    ####
    assert catalog.find(part_number="ADIS16501-2BMLZ").hardware.accelerometer_range.default == pytest.approx(14)
####


@pytest.mark.parametrize("name", [d.name for d in catalog.search(manufacturer="ADI")])
def test_published_walk_and_density_round_trip(name: str) -> None:
    device = catalog[name]
    spec = device.published
    assert spec is not None
    profile = device.resolve()
    config = profile.config
    assert [degrees(n) * 60 for n in densities(config.gyroscope)] == pytest.approx(spec.arw_deg_sqrt_h)
    assert [n * 60 for n in densities(config.accelerometer)] == pytest.approx(spec.vrw_m_s_sqrt_h)
    if name != "ADIS16470":
        assert not profile.metadata.active
        assert profile.sample_period_s == (0.00025 if name.startswith("ADIS1657") else 0.0005)
        for axis in (config.accelerometer, config.gyroscope):
            assert axis.turn_on_bias_std == axis.bias_std == axis.flicker_bias_std == 0
            assert axis.bias_correlation_time is None
            assert axis.quantization_step is None
        ####
    ####
    if name.startswith("ADIS16505"):
        assert device.profiles == ("nominal",)
        return
    ####
    assert spec.gyro_density_deg_s_sqrt_hz is not None
    band = device.resolve("band_density").config
    assert [degrees(n) for n in densities(band.gyroscope)] == pytest.approx(spec.gyro_density_deg_s_sqrt_hz)
    assert [n / 9.80665e-6 for n in densities(band.accelerometer)] == pytest.approx(spec.accel_density_ug_sqrt_hz)
####


def test_directional_comparison() -> None:
    device = catalog.find(part_number="ADIS16507-1BMLZ")
    assert device.published is not None
    assert device.published.gyro_stability_deg_h == (1.5, 2.3, 1.7)
    assert device.parameters["arw_x"].default == pytest.approx(.13)
    assert device.parameters["arw_z"].default == pytest.approx(.19)
    assert device.describe("band_density")["gyro_noise_z"].default == pytest.approx(.0043)
####
