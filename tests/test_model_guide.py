"""The reviewed profile, slow sensitivity and two independent notions of time."""

from hashlib import sha256
from math import degrees

import numpy as np
import pytest

from imu_catalog.qualification import (
    AxisTrace,
    instrument_class,
    load_ledger,
    model_guide,
    resolve_for_horizon,
)
from imu_catalog.qualification.guide import _agreement


def test_guide_tracks_the_exact_configuration_and_reviewed_options() -> None:
    compared: set[tuple[str, str]] = set()
    for row in load_ledger().reviews:
        if row.decision == "reference":
            with pytest.raises(ValueError, match="hardware"):
                model_guide(row.device, row.profile)
            ####
            continue
        ####
        guide = model_guide(row.device, row.profile)
        assert guide.instrument.packaging != "unclassified"
        assert guide.coverage.draw_seed == row.draw_seed
        assert sha256(guide.selected.config.model_dump_json().encode()).hexdigest() == row.config_sha256
        assert guide.gyro.review == guide.accel.review == row
        assert guide.coverage.physical_run_limit_s is None
        condition = row.device.startswith("hg") and row.profile in {"standard", "full_temperature", "ten_year"}
        if row.profile != "nominal" and not condition:
            assert guide.extended is None and guide.project(7200).extended is None
            with pytest.raises(ValueError, match="six-axis"):
                guide.agreement("gyro", extended=True)
            ####
            continue
        ####
        compared.add((row.device, row.profile))
        scenario = guide.extended
        assert scenario is not None and scenario.base_sha256 == row.config_sha256
        assert scenario in resolve_for_horizon(row.device, row.profile, duration_s=86400, mode="research").duration_cases
        for hour in (2, 4, 8, 12, 24):
            check = scenario.comparison_at(hour * 3600)
            assert check
            projected = guide.project(hour * 3600)
            assert projected.physical_run_limit_s is None and projected.extended
            assert projected.elapsed_s == pytest.approx(check.seconds)
            np.testing.assert_allclose(projected.selected.angle_rad, check.gyro_rad, rtol=1.5e-7)
            np.testing.assert_allclose(projected.extended.angle_rad, check.scenario_gyro_rad, rtol=1.5e-7)
            np.testing.assert_allclose(projected.extended.velocity_m_s, check.scenario_accel_m_s, rtol=1.5e-7)
        ####
    ####
    assert {("sbg_pulse_40", "nominal"), ("hg1930ca50", "standard"), ("hg4930ba51", "ten_year")} <= compared
####


def test_classification_is_channel_specific() -> None:
    ring = instrument_class("hg5700aa01")
    tactical = instrument_class("hg1700ag58")
    assert ring.gyro == tactical.gyro == "Ring laser"
    assert ring.grade != tactical.grade and ring.accel != tactical.accel
    assert instrument_class("hg4930ca51").gyro != ring.gyro
    assert instrument_class("cat_3338538").gyro is None
    assert instrument_class("intel_realsense_l515").packaging != instrument_class("bmi085").packaging
    with pytest.raises(ValueError):
        instrument_class("ideal")
    ####
####


def test_primary_brackets_respect_edge_readings_bands_gaps_and_record_length() -> None:
    trace = AxisTrace(
        (1.0, 2.0, 3.0, 4.0, 5.0, 25.0, 30.0, 40.0, 60.0),
        (1.0,) * 9,
        (1.0,) * 9,
        source_interval_si=((1.0, 1.0),) * 2 + ((0.1, 2.0),) + ((1.0, 1.0),) * 6,
        supplemental_s=(60.0,),
        edge_position_decades=0.02,
    )
    assert _agreement(trace, None).brackets_s == ((1.0, 2.0), (4.0, 5.0), (25.0, 40.0))
    screened = _agreement(trace, 60.0)
    assert screened.brackets_s == ((1.0, 2.0), (4.0, 5.0), (25.0, 30.0))
    assert screened.last_s == 30.0
    with pytest.raises(ValueError):
        trace.matching_brackets(eligible=(False,))
    ####
    assert model_guide("sbg_pulse_40").agreement("gyro") == {}
    assert model_guide("intel_realsense_l515").agreement("gyro") == {}
    assert set(model_guide("ADIS16470").agreement("gyro")) == {"unspecified"}
    real = model_guide("ADIS16475-1")
    assert real.agreement("gyro")["X"].brackets_s != real.agreement("gyro", extended=True)["X"].brackets_s
####


def test_pulse_startup_is_independent_of_allan_agreement() -> None:
    guide = model_guide("sbg_pulse_40")
    initial = guide.project(3600)
    known = guide.project(3600, gyro_startup_rad_s=0.0)
    assert initial.extended and known.extended
    axis = guide.selected.config.gyroscope
    extended = guide.extended
    assert extended and isinstance(axis.turn_on_bias_std, float)
    # The profile maps the published 250 °/h figure to a turn-on sigma by assumption.
    assert degrees(axis.turn_on_bias_std) * 3600 == pytest.approx(250)
    for before, after in ((initial.selected, known.selected), (initial.extended, known.extended)):
        np.testing.assert_allclose(
            before.angle_rad, np.hypot(after.angle_rad, 3600 * axis.turn_on_bias_std), rtol=1e-12
        )
    ####
    # After startup correction the sensitivity keeps the stationary initial draw.
    # Each independent innovation enters the uncorrected integral n, n-1, ..., 1 times.
    dt = guide.selected.sample_period_s
    n = round(3600 / dt)
    drive = extended.config.gyroscope.bias_random_walk_density
    assert isinstance(drive, float) and isinstance(axis.bias_std, float)
    expected = (
        axis.white_noise_density**2 * n * dt
        + (axis.bias_std * n * dt)**2
        + drive**2 * dt**3 * n * (n + 1) * (2*n + 1) / 6
    )
    np.testing.assert_allclose(np.square(known.extended.angle_rad), expected, rtol=1e-10)
    assert 0 < known.selected.angle_rad[0] < known.extended.angle_rad[0]
    assert initial.selected.velocity_m_s == known.selected.velocity_m_s
    assert known.startup_adjusted and not initial.startup_adjusted
    residual = (0.0, 0.0001, 0.0002)
    custom = guide.project(3600, gyro_startup_rad_s=residual)
    assert custom.extended
    for before, after in ((known.selected, custom.selected), (known.extended, custom.extended)):
        np.testing.assert_allclose(after.angle_rad, np.hypot(before.angle_rad, 3600 * np.asarray(residual)))
    ####
    assert guide.project(0.5).extended is None
    for duration in (0.0, guide.selected.sample_period_s / 2, float("nan"), 86401.0):
        with pytest.raises(ValueError, match="duration"):
            guide.project(duration)
        ####
    ####
####


@pytest.mark.parametrize("device", ["sbg_pulse_40", "hg1930ca50", "hg1700ag58"])
@pytest.mark.parametrize("invalid", [-1e-8, float("inf"), (0., -1e-6, 0.)])
def test_startup_rejects_invalid_spread_before_combining(device: str, invalid: float | tuple[float, float, float]) -> None:
    guide = model_guide(device)
    assert guide.extended
    with pytest.raises(ValueError):
        guide.project(3600, gyro_startup_rad_s=invalid)
    ####
####
