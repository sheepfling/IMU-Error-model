from pathlib import Path

import numpy as np
import pytest

from examples.catalog_experiments import triad
from imu_error_model import (
    AxisCalibration,
    AxisConfig,
    ImuConfig,
    ImuModel,
    ImuModelCheckpoint,
    characterize_imu_error_process,
    load_profile,
    save_profile,
)


def test_pair_geometry_and_gain_covariance() -> None:
    angles = (0.1, -0.2, 0.05)
    sigma = (0.02, 0.03, 0.01)
    cal = AxisCalibration(nonorthogonality_rad=angles, scale_factor_std=sigma, quadratic_factor=0.1, cubic_factor=-0.2)
    projection = cal.projection()
    a, b, c = -np.sin(angles)
    np.testing.assert_allclose(projection @ projection.T, [[1, a, b], [a, 1, c], [b, c, 1]])
    cfg = ImuConfig(
        accelerometer=AxisConfig(calibration=cal, measurement_range=5, scale_factor=0.1, apply_clipping=False),
        output_scale_accelerometer=2,
    )
    rate = np.array([2.0, -1.0, 3.0])
    response = rate + 0.1 * rate**2 / 5 - 0.2 * rate**3 / 25
    expected = 0.5 * projection @ (1.1 * response)
    h = 0.5 * projection @ np.diag(response)
    covariance = h @ np.diag(np.square(sigma)) @ h.T
    estimate = characterize_imu_error_process(cfg, dt=0.25, nominal_acceleration=rate).accelerometer
    np.testing.assert_allclose(estimate.deterministic_increment_mean, expected - 0.5 * rate)
    np.testing.assert_allclose(estimate.marginal_increment_covariance, covariance)
    np.testing.assert_array_equal(estimate.conditional_increment_covariance, np.zeros((3, 3)))
    assert estimate.persistent.state_block_labels == ("scale_factor",)
    np.testing.assert_array_equal(estimate.persistent.transition, np.eye(3))
    np.testing.assert_array_equal(estimate.persistent.process_covariance, np.zeros((3, 3)))
    assert not characterize_imu_error_process(cfg, dt=0.25).accelerometer.marginal_increment_covariance.any()
    model = ImuModel(cfg, np.random.default_rng(191))
    runs = []
    for _ in range(2500):
        model.reset()
        model.measure(0, np.zeros(3), np.eye(3))
        runs.append(model.measure(0.25, 0.25 * rate, np.eye(3)).delta_v)
    ####
    # Five standard errors for Gaussian sample means and covariance entries.
    v = np.diag(covariance)
    assert np.all(abs(np.mean(runs, axis=0) - expected) < 5 * np.sqrt(v / len(runs)))
    assert np.all(
        abs(np.cov(runs, rowvar=False) - covariance) < 5 * np.sqrt((np.outer(v, v) + covariance**2) / (len(runs) - 1))
    )
####


def test_reset_and_resume(tmp_path: Path) -> None:
    channel = AxisConfig(calibration=AxisCalibration(scale_factor_std=(0.01, 0, 0.02)))
    cfg = ImuConfig(accelerometer=channel, gyroscope=channel)
    path = tmp_path / "cal.json"
    save_profile(cfg, path)
    assert load_profile(path) == cfg
    model = ImuModel(cfg, np.random.default_rng(80))
    model.measure(0, np.zeros(3), np.eye(3))
    checkpoint = ImuModelCheckpoint.model_validate_json(model.snapshot().model_dump_json())
    accel, gyro = checkpoint.accelerometer_gain_draw, checkpoint.gyroscope_gain_draw
    assert accel and gyro and accel != gyro
    t = 0.1
    rotation = np.array([[np.cos(t), -np.sin(t), 0], [np.sin(t), np.cos(t), 0], [0, 0, 1.0]])
    sample = model.measure(1, np.ones(3), rotation)
    np.testing.assert_allclose(sample.delta_theta, [0, 0, t * (1 + gyro[2])])
    np.testing.assert_allclose(sample.delta_v, 1 + np.array(accel))
    np.testing.assert_allclose(
        model.measure(2, 2 * np.ones(3), rotation).delta_v, rotation.T @ np.ones(3) * (1 + np.array(accel))
    )
    model.reset()
    assert model.snapshot().accelerometer_gain_draw != accel
    model.restore(checkpoint)
    resumed = model.measure(1, np.ones(3), rotation)
    np.testing.assert_array_equal(resumed.delta_v, sample.delta_v)
    np.testing.assert_array_equal(resumed.delta_theta, sample.delta_theta)
    for bad in (None, (1, 1, 1), (np.nan, 0, 0)):
        with pytest.raises(ValueError):
            ImuModelCheckpoint.model_validate({**checkpoint.model_dump(), "accelerometer_gain_draw": bad})
        ####
    ####
####


def test_disabled_calibration_preserves_stream_and_legacy_keys() -> None:
    def run(cal: AxisCalibration | None) -> ImuModelCheckpoint:
        cfg = ImuConfig(gyroscope=AxisConfig(calibration=cal, white_noise_density=0.1))
        model = ImuModel(cfg, np.random.default_rng(3))
        model.measure(0, np.zeros(3), np.eye(3))
        model.measure(1, np.ones(3), np.eye(3))
        return model.snapshot()
    ####

    old = run(None)
    assert "gain_draw" not in old.model_dump_json()
    assert "calibration" not in AxisConfig().model_dump()
    assert old.rng_state == run(AxisCalibration()).rng_state
####


def test_invalid_calibration() -> None:
    for angles in ((1.0, 1.0, 1.0), (np.pi / 2, 0.0, 0.0), (0.0, np.nan, 0.0)):
        with pytest.raises(ValueError):
            AxisCalibration(nonorthogonality_rad=angles)
        ####
    ####
    with pytest.raises(ValueError):
        AxisCalibration(scale_factor_std=(1, -1, 0))
    ####
    cal = AxisCalibration(cubic_factor=0.01)
    with pytest.raises(ValueError):
        AxisConfig(calibration=cal)
    ####
    with pytest.raises(ValueError):
        AxisConfig(calibration=cal, measurement_range=5, nonlinear_factor=0.1)
    ####
    with pytest.raises(ValueError):
        characterize_imu_error_process(ImuConfig(), dt=1, nominal_angular_rate=[0, np.nan, 0])
    ####
####


def test_triad_figure() -> None:
    for effect, start in (("Quadratic", -3.6), ("Cubic", -4.4)):
        series = triad(effect).plots[0].lines["Output X"]
        np.testing.assert_allclose([series[0], series[-1]], [start, 4.4])
    ####
    assert triad("Run gain", 31) != triad("Run gain", 32)
####
