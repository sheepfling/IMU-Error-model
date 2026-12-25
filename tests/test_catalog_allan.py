"""The multiscale sampler must average the native process, including its endpoint."""

import numpy as np
import pytest

from examples.catalog_allan import block_samples, block_transition, ensemble, predictions
from examples.catalog_experiments import ou_variance
from examples.qualify_catalog import record
from imu_error_model import AxisConfig, ImuConfig, catalog
from imu_error_model.analysis import allan_variance


@pytest.mark.parametrize("time", [None, 0.1, 10000.0])
@pytest.mark.parametrize("size", [1, 4, 64])
def test_block_has_native_joint_covariance(time: float | None, size: int) -> None:
    dt = 0.01
    a, cov = block_transition(dt, time, size)
    phi = np.exp(-dt / time) if time else 1.0
    variance = -np.expm1(-2 * dt / time) if time else dt
    # Explicitly propagate each native innovation to the endpoint and average.
    weights = phi ** np.arange(size)
    jac = np.array([weights, np.cumsum(weights) / size])
    np.testing.assert_allclose(cov, variance * jac @ jac.T, rtol=1e-12)
    np.testing.assert_allclose(a[:, 0], np.array([phi**size, phi * np.mean(weights)]), rtol=1e-12)
####


def test_stationary_native_and_block_means_agree() -> None:
    cfg = AxisConfig(bias_std=0.003, bias_correlation_time=0.125)
    dt = 0.01
    native = record(ImuConfig(gyroscope=cfg), dt, 59, 16384)[:, 3:].reshape(-1, 8, 3).mean(axis=1)
    reduced = block_samples(cfg, dt, 8, np.random.default_rng(71), 2048, 1)[:, 0]
    # Exact covariance of the difference of two adjacent native block averages.
    index = np.arange(16)
    corr = np.exp(-dt * np.abs(index[:, None] - index) / 0.125)
    weights = np.repeat([1.0, -1.0], 8) / 8
    expected = 0.003**2 * (weights @ corr @ weights) / 2
    for series in (native, reduced):
        _, var = allan_variance(series, 8 * dt, [1], overlapping=True)
        # Independent axes, conservative correlation allowance. For a stationary
        # Gaussian difference, lag-k squared-value correlation is rho(k)^2.
        lag = np.arange(1, 2048)
        rho = np.array(
            [weights @ np.exp(-dt * np.abs(index[:, None] - index + 8 * k) / 0.125) @ weights for k in lag]
        ) / (weights @ corr @ weights)
        rel_se = np.sqrt(2 * (1 + 2 * np.sum(rho**2)) / (2047 * 3))
        assert abs(var.mean() / expected - 1) < 5 * rel_se
    ####
####


def test_signatures_and_extremes() -> None:
    cfg = ImuConfig(gyroscope=AxisConfig(white_noise_density=0.002, bias_std=0.0001, turn_on_bias_std=1.0))
    dev, var = predictions(cfg, 0.001)
    terms = dev.components["Gyro X"]
    assert set(terms) == {"Rate random walk", "White model"}
    for name, slope in [("White model", -0.5), ("Rate random walk", 0.5)]:
        np.testing.assert_allclose(np.diff(np.log(terms[name])) / np.diff(np.log(dev.tau)), slope, atol=1e-12)
    ####
    np.testing.assert_allclose(np.square(dev.values["Gyro X"]), var.values["Gyro X"])
    assert dev.landmarks["Gyro X"][0].seconds == pytest.approx(20 * np.sqrt(3))
    np.testing.assert_allclose(ou_variance(np.array([1e-15, 1e15]), 1.0, 1.0), [2e-15 / 3, 2e-15], rtol=1e-12, atol=0)
    flicker = predictions(catalog["ADIS16470"].resolve().config, 0.0005)[1].components["Gyro X"]
    np.testing.assert_allclose(
        flicker["Flicker"], np.sum([v for k, v in flicker.items() if k.startswith("Flicker ·")], axis=0)
    )
####


def test_ensemble_support_and_cache(tmp_path) -> None:
    cfg = catalog["hg1930ca50"].resolve().config
    values = ensemble(cfg, 0.01, 12, tmp_path)
    assert values == ensemble(cfg, 0.01, 12, tmp_path)
    assert values == ensemble(cfg, 0.01, 12, tmp_path / "other")
    assert values.cache_key != ensemble(cfg, 0.01, 13, tmp_path).cache_key
    assert np.all(np.diff(values.tau) > 0)
    np.testing.assert_allclose(values.tau, np.array(values.block_size) * values.cluster_size * 0.01)
    np.testing.assert_array_equal(values.differences, values.blocks - 2 * np.array(values.cluster_size) + 1)
    assert np.all(np.array(values.duration_s) >= 16 * np.array(values.tau))
    spread = np.array(values.variance["Gyro X"])
    assert np.all(np.diff(spread, axis=0) >= 0)
    np.testing.assert_allclose(np.square(values.deviation["Gyro X"]), spread)
    np.testing.assert_allclose(spread[1], 0.001**2 / np.array(values.tau), rtol=0.35)
    assert not predictions(cfg, 0.01)[0].landmarks["Gyro X"]
####
