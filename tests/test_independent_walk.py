"""The independent bias walk survives sampling, serialization and analysis."""

import numpy as np
import pytest

from examples.catalog.allan import block_samples, ensemble, predictions
from examples.catalog.experiments import signatures, stochastic_reference
from examples.qualification.qualify_catalog import CLUSTERS, theoretical
from imu_error_model import AxisConfig, ImuConfig, ImuModel, ImuModelCheckpoint, characterize_imu_error_process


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
    walk = AxisConfig(bias_random_walk_density=0.5)
    np.testing.assert_array_equal(theoretical(legacy, 0.1), theoretical(walk, 0.1))
    for i, size in enumerate(CLUSTERS):
        # Direct triangular weights on native innovations, including both endpoints.
        weights = np.r_[np.arange(1, size + 1), np.arange(size - 1, 0, -1)] / size
        expected = 0.5**2 * 0.1 * (weights @ weights) / 2
        np.testing.assert_allclose(theoretical(walk, 0.1)[i] ** 2, expected)
    ####
####


def test_joint_allan_statistics(tmp_path) -> None:
    cfg = stochastic_reference()
    config = ImuConfig(gyroscope=cfg)
    dt = 1 / 16
    dev, variance = predictions(config, dt)
    t = np.array(dev.tau)
    theory = signatures(t)
    for name, exponent in (("Walk", 1), ("White", -1)):
        np.testing.assert_allclose(theory[name] / theory[name][0], (t / t[0]) ** exponent)
    ####
    assert 7 < t[theory["Gauss–Markov"].argmax()] < 9
    np.testing.assert_allclose(np.deg2rad(dev.values["Gyro X"]) ** 2, theory["Combined"])
    np.testing.assert_allclose(np.square(dev.values["Gyro X"]), variance.values["Gyro X"])
    runs = ensemble(config, dt, 81, tmp_path)
    expected = np.sqrt(signatures(np.array(runs.tau))["Combined"])
    relative = np.abs(np.deg2rad(runs.deviation["Gyro X"][1]) / expected - 1)
    assert np.quantile(relative, 0.95) < 0.12
    # Independent pairs of block means. Compare against exact discrete
    # expectations with six standard errors for a Gaussian second moment.
    n = 4096
    for size, target in zip(CLUSTERS, theoretical(cfg, dt), strict=True):
        pair = block_samples(cfg, dt, size, np.random.default_rng(98), 2, n)
        mean = np.mean((pair[1] - pair[0]) ** 2, axis=0) / 2
        np.testing.assert_allclose(mean, target**2, rtol=6 * np.sqrt(2 / n))
    ####
####


def test_joint_native_reset_ensemble() -> None:
    # Make the diffusion visible in adjacent samples. The two-sample
    # estimator cancels the much larger, constant turn-on offset.
    axis = stochastic_reference().model_copy(update={"bias_random_walk_density": 0.012})
    config = ImuConfig(gyroscope=axis)
    dt = 1.0
    model = ImuModel(config, rng=np.random.default_rng(169))
    n = 2048
    differences = np.empty((n, 3))
    zero, orientation = np.zeros(3), np.eye(3)
    for i in range(n):
        model.reset()
        model.measure(0, zero, orientation)
        first = model.measure(dt, zero, orientation).angular_rate
        differences[i] = model.measure(2 * dt, zero, orientation).angular_rate - first
    ####
    variance = np.mean(differences**2, axis=0) / 2
    np.testing.assert_allclose(variance, theoretical(axis, dt)[0] ** 2, rtol=6 * np.sqrt(2 / n))
####
