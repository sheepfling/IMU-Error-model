"""The independent bias walk survives sampling, serialization and analysis."""

import numpy as np
import pytest

from imu_error_model import AxisConfig, ImuConfig, ImuModel, ImuModelCheckpoint, characterize_imu_error_process


def stochastic_reference() -> AxisConfig:
    """Illustrative single-axis statistics shared by all three gyro axes, SI."""
    return AxisConfig(
        white_noise_density=0.004,
        turn_on_bias_std=0.01,
        bias_std=0.002,
        bias_correlation_time=4.0,
        bias_random_walk_density=0.00055,
        flicker_bias_std=0.002,
        flicker_min_correlation_time=0.05,
        flicker_max_correlation_time=80.0,
        apply_clipping=False,
    )
####


def test_walk_checkpoint_and_covariance() -> None:
    axis = stochastic_reference()
    config = ImuConfig(gyroscope=axis, accelerometer=AxisConfig(bias_random_walk_density=(1.0, 0.0, 2.0)))
    dt = 1 / 16
    stats = characterize_imu_error_process(config, dt=dt, process_age_at_interval_start_s=2)
    state = stats.gyroscope.persistent
    assert state.state_block_labels[:3] == ("turn_on_bias", "in_run_bias", "bias_random_walk")
    assert len(state.state_block_labels) == 11
    np.testing.assert_allclose(state.transition[3:6, 3:6], np.eye(3) * np.exp(-dt / 4))
    np.testing.assert_array_equal(state.transition[6:9, 6:9], np.eye(3))
    np.testing.assert_array_equal(state.process_covariance[3:6, 6:9], 0)
    np.testing.assert_allclose(state.end_covariance[6:9, 6:9], np.eye(3) * 0.00055**2 * (2 + dt))
    np.testing.assert_allclose(stats.accelerometer.persistent.prior_bias_covariance, np.diag([1, 0, 4]) * (2 + dt))
    model = ImuModel(config, rng=np.random.default_rng(22))
    zero, orientation = np.zeros(3), np.eye(3)
    for i in range(10):
        model.measure(i * dt, zero, orientation)
    ####
    saved = model.snapshot()
    assert saved.gyroscope_walk and saved.gyroscope_walk != saved.gyroscope_bias
    assert saved.accelerometer_walk and saved.accelerometer_walk[1] == 0
    other = ImuModel.from_checkpoint(ImuModelCheckpoint.model_validate_json(saved.model_dump_json()))
    for run in (model, other):
        run.measure(10 * dt, zero, orientation)
    ####
    assert model.snapshot() == other.snapshot()
    with pytest.raises(ValueError, match="walk state"):
        model.restore(saved.model_copy(update={"gyroscope_walk": None}))
    ####
    model.reset()
    assert model.snapshot().gyroscope_walk == (0, 0, 0)
####


def test_legacy_walk_contract() -> None:
    legacy = AxisConfig(bias_std=0.5)
    assert "bias_random_walk_density" not in legacy.model_dump()
    sample = ImuModel(ImuConfig(gyroscope=legacy), rng=np.random.default_rng(22))
    assert "gyroscope_walk" not in sample.snapshot().model_dump()
    with pytest.raises(ValueError, match="once"):
        AxisConfig(bias_std=0.5, bias_random_walk_density=1.0)
    ####
    with pytest.raises(ValueError, match="non-negative"):
        AxisConfig(bias_random_walk_density=(0, -1, 0))
    ####
####
