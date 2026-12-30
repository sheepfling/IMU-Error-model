"""Engineering comparisons retain evidence boundaries and independent startup variance."""

from math import hypot

import numpy as np
import pytest

from imu_catalog.qualification.transitions import native_moments
from imu_error_model import AxisConfig
from imu_catalog import catalog
from imu_catalog.qualification import model_guide, resolve_for_horizon
from research.allan.models.triads import IncompatibleTimes, combine


def test_all_engineering_runs_preserve_profile_and_known_startup():
    for row in catalog.offerings():
        check = resolve_for_horizon(
            row.device, row.profile, duration_s=86400, mode="research", seed=117 if row.requires_seed else None
        )
        runs = check.engineering_runs()
        assert runs[-1].config == check.profile.config and runs[-1].role == "control"
        adjusted = check.engineering_runs(gyro_startup_rad_s=0, accel_startup_m_s2=0)
        for before, after in zip(runs, adjusted, strict=True):
            assert not before.startup_adjusted and after.startup_adjusted
            assert after.case == before.case and after.physical_run_limit_s is None
            for previous, changed, original in (
                (before.config.gyroscope, after.config.gyroscope, check.profile.config.gyroscope),
                (before.config.accelerometer, after.config.accelerometer, check.profile.config.accelerometer),
            ):
                assert previous.model_copy(update={"turn_on_bias_std": changed.turn_on_bias_std}) == changed
                np.testing.assert_allclose(
                    np.square(previous.turn_on_bias_std),
                    np.square(changed.turn_on_bias_std) + np.square(original.turn_on_bias_std),
                    rtol=1e-12,
                )
            ####
        ####
    ####
####


def test_independent_offset_does_not_remove_frozen_bias():
    check = resolve_for_horizon("hg5700aa01", duration_s=86400, mode="research")
    residual = (1e-6, 2e-6, 3e-6)
    proxy, walk, base = check.engineering_runs(gyro_startup_rad_s=residual)
    assert walk.config.gyroscope.turn_on_bias_std == proxy.config.gyroscope.turn_on_bias_std
    assert base.config.gyroscope.turn_on_bias_std == residual
    assert base.config.accelerometer == check.profile.config.accelerometer
    gm = check.profile.config.gyroscope.bias_std
    assert isinstance(gm, float)
    np.testing.assert_allclose(proxy.config.gyroscope.turn_on_bias_std, [hypot(x, gm) for x in residual])
    with pytest.raises(ValueError):
        check.engineering_runs(accel_startup_m_s2=-1.0)
    ####
    with pytest.raises(ValueError):
        resolve_for_horizon("sbg_pulse_80", averaging_s=7200, mode="research").engineering_runs()
    ####
####


@pytest.mark.parametrize(
    "name,role",
    [
        ("sbg_pulse_80", "study"),
        ("sbg_pulse_40", "sensitivity"),
        ("hg4930ca51", "proxy"),
        ("hg1930ca50", "sensitivity"),
    ],
)
def test_engineering_roles_and_drift(name, role):
    check = resolve_for_horizon(name, duration_s=86400, mode="research")
    alt, *_, base = check.engineering_runs(gyro_startup_rad_s=0.0)
    assert alt.role == role
    if name == "sbg_pulse_40":
        dt = check.profile.sample_period_s

        expected = model_guide(name).project(86400, gyro_startup_rad_s=0.)
        assert expected.extended
        for run, output in ((alt, expected.extended), (base, expected.selected)):
            result = native_moments(run.config.gyroscope, dt, round(expected.elapsed_s / dt))
            np.testing.assert_allclose(result.integral_sigma, output.angle_rad, rtol=1e-12, atol=0)
        ####
        assert expected.extended.angle_rad[0] > expected.selected.angle_rad[0] > 0
    ####
####


def test_three_axis_fits_preserve_white_and_reject_incompatible_drift_times():
    t = np.array([1.0, 100.0])
    white = np.array([1.0, 2.0, 3.0])
    base = AxisConfig.model_validate({"noise_covariance": np.diag(white**2).tolist()})
    rows = []
    for n, drive in zip(white, [0.01, 0.02, 0.03], strict=True):
        expectation = np.sqrt(n**2 / t + drive**2 * t / 3)
        trial = dict(correlation_s=None, amplitudes_si={"R": drive}, predicted_over_reading=expectation)
        rows.append(dict(trace=dict(tau_s=t, observed_si=[1.0, 1.0]), exploratory_choice="R", candidates={"R": trial}))
    ####
    combined = combine(base, rows)
    assert combined.noise_covariance == base.noise_covariance
    assert combined.bias_random_walk_density == (0.01, 0.02, 0.03)
    for i, row in enumerate(rows):
        row["candidates"]["R"]["correlation_s"] = float(i + 1)
    ####
    with pytest.raises(IncompatibleTimes):
        combine(base, rows)
    ####
####
