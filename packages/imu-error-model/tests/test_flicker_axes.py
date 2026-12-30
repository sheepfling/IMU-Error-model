"""XYZ Allan targets, state continuity, and scalar compatibility."""

import numpy as np
import pytest

from imu_error_model import AxisConfig, ImuConfig, characterize_imu_error_process
from imu_error_model.processes import FlickerBiasProcess, flicker_component_parameters


def bank(level) -> AxisConfig:
    return AxisConfig(
        flicker_bias_std=level, flicker_min_correlation_time=1, flicker_max_correlation_time=100, flicker_components=3
    )
####


def test_xyz_calibration_and_covariance() -> None:
    axis = bank((0, 0.1, 0.3))
    cfg = ImuConfig(gyroscope=axis)
    assert ImuConfig.model_validate_json(cfg.model_dump_json()) == cfg
    times, levels = flicker_component_parameters(axis)
    assert levels.shape == (3, 3)
    for j, expected in enumerate([0, 0.1, 0.3]):
        variance = sum(FlickerBiasProcess.allan_variance(s[j] ** 2, t, 10) for t, s in zip(times, levels, strict=True))
        assert np.sqrt(variance) == pytest.approx(expected)
    ####
    persistent = characterize_imu_error_process(cfg, dt=0.01, process_age_at_interval_start_s=3).gyroscope.persistent
    np.testing.assert_allclose(persistent.end_covariance, np.diag(levels.ravel() ** 2))
####


def test_seeded_scalar_compatibility_and_zero() -> None:
    for scalar in (0.0, 0.01):
        a, b = [FlickerBiasProcess(bank(x)) for x in (scalar, (scalar,) * 3)]
        left, right = np.random.default_rng(94), np.random.default_rng(94)
        a.reset(left)
        b.reset(right)
        for dt in (0.1, 0.1, 2.0):
            np.testing.assert_array_equal(a.step(dt, left), b.step(dt, right))
        ####
        assert left.bit_generator.state == right.bit_generator.state
    ####
    assert b.snapshot().shape == (3, 3)
####


def test_invalid_targets() -> None:
    for level in [(0, 1), (1, 2, 3, 4), (-0.1, 0, 1), (0, np.nan, 1), (0, np.inf, 1)]:
        with pytest.raises(ValueError):
            bank(level)
        ####
    ####
    with pytest.raises(ValueError, match="bounds"):
        AxisConfig(flicker_bias_std=(0, 0, 1))
    ####
    assert flicker_component_parameters(AxisConfig(flicker_bias_std=(0, 0, 0)))[0].size == 0
####
