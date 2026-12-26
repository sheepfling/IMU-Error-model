"""Check the Pulse source choices independently of the simulator defaults."""

from math import degrees

import pytest

from imu_error_model import catalog


@pytest.mark.parametrize("model,limit,walk,vrw,stability,repeat,volume", [
    ("Pulse-20", 1000, .18, .03, 7, 750, 4.78648),
    ("Pulse-40 V1", 490, .08, .02, .8, 250, 11.172),
    ("Pulse-40 V2", 499, .08, .02, .5, 150, 11.172),
    ("Pulse-80 OEM", 400, .01, .02, .1, 20, 97.344),
    ("Pulse-80 Box", 400, .01, .02, .1, 20, 158.368),
])
def test_pulse_comparison(model: str, limit: int, walk: float, vrw: float, stability: float,
                          repeat: int, volume: float) -> None:
    device = catalog.find(model=model)
    spec = device.published
    assert spec and spec.source and spec.package
    assert spec.source.history_url and spec.source.revision and spec.package.source.revision
    assert spec.package.volume_cm3 == pytest.approx(volume)
    assert spec.package.power_upper_bound == model.startswith("Pulse-80")
    assert spec.gyro_stability_deg_h == (stability,) * 3
    assert spec.gyro_repeatability_deg_h == pytest.approx((repeat,) * 3)
    assert spec.gyro_ranges_deg_s[0] == limit
    reference = device.resolve("random_walk" if model == "Pulse-40 V1" else "nominal")
    assert not reference.metadata.active
    assert reference.metadata.sources[0].url == spec.source.url
    assert spec.max_output_hz == 1 / reference.sample_period_s == 2000
    a, g = reference.config.accelerometer, reference.config.gyroscope
    assert g.measurement_range and degrees(g.measurement_range) == pytest.approx(limit)
    assert degrees(g.white_noise_density) * 60 == pytest.approx(walk)
    assert a.white_noise_density * 60 == pytest.approx(vrw)
    assert a.bias_std == g.bias_std == a.turn_on_bias_std == g.turn_on_bias_std == 0
    if model == "Pulse-20":
        assert device.profiles == ("nominal",)
        assert spec.gyro_sampling_hz == 10000 and spec.accel_sampling_hz == 4000
        return
    ####
    band = device.resolve("band_density").config
    assert degrees(band.gyroscope.white_noise_density) * 3600 == pytest.approx(
        .7 if model.startswith("Pulse-80") else 5)
    assert band.accelerometer.white_noise_density / 9.80665e-6 == pytest.approx(
        45 if model.startswith("Pulse-80") else 40)
    assert band.gyroscope.bias_std == band.accelerometer.turn_on_bias_std == 0
####


def test_pulse_generations_use_revision_specific_calibration() -> None:
    assert len(catalog.manufacturer("SBG").family("sbg_pulse").devices) == 5
    legacy = catalog["sbg_pulse_40"]
    assert legacy is catalog.find(model="Pulse-40 V1") is catalog.find(model="Pulse-40")
    assert legacy.resolve().metadata.active and legacy.resolve().metadata.revision == "Pulse-40-V1-fw3-v2"
    assert legacy.resolve().config.accelerometer.turn_on_bias_std == pytest.approx(.01348414375)
    assert legacy.published and legacy.published.accel_repeatability_ug is None
    # V1 performance table, one year accelerated aging. Use positive magnitudes.
    cfg = legacy.resolve().config
    for axis, ppm in [(cfg.accelerometer, 300), (cfg.gyroscope, 1000)]:
        assert axis.scale_factor == pytest.approx(ppm * 1e-6)
        assert axis.nonlinear_factor == pytest.approx(25e-6)
    ####
    v2 = catalog.find(model="Pulse-40 OEM")
    assert v2 is catalog.find(model="Pulse-40 V2")
    assert v2.published and v2.published.source and v2.published.source.preliminary
    assert v2.published.accel_stability_ug == (6, 6, 6)
    assert v2.published.accel_repeatability_ug == 1250
    assert v2.published.gyro_ranges_deg_s == (499, 4000)
####
