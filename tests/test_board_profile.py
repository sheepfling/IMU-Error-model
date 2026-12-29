"""Reproduce the 100 Hz BMI088 board parameters independently of the 200 Hz chip control."""

from math import radians, sqrt

import numpy as np
import pytest

from examples.catalog.allan import predictions
from imu_catalog import catalog
from imu_catalog.qualification import figure_comparison, model_guide, repeated_studies
from imu_catalog.qualification.analytical import ou_variance
from imu_catalog.qualification.transitions import density_covariance
from research.allan.models.peak import bounded
from research.allan.validation.bmi088 import board_readings, board_residuals, record_scatter
from research.units import xyz

STUDY = "huang_experimental"


@pytest.mark.parametrize(("size", "runs"), [(0, 2), (3, 2), (512, 2), (128, 1)])
def test_record_replay_requires_whole_native_blocks_and_multiple_paths(size: int, runs: int) -> None:
    with pytest.raises(ValueError, match="full native blocks"):
        next(record_scatter([], size=size, runs=runs))
    ####
####


def test_fixed_walk_is_additive_and_cannot_be_fitted_twice() -> None:
    t = np.geomspace(.01, 7200., 25)
    kernel = ou_variance(t, 12., 1.)
    observed = np.sqrt(.02**2 / t + .001**2 * t / 3 + .03**2 * kernel)
    result = bounded(t, observed, .02, {"G": kernel}, drive=.001)
    assert result.amplitudes_si["G"] == pytest.approx(.03)
    for invalid in (-.1, np.nan, np.inf, .001):
        with pytest.raises(ValueError, match="fixed bias drive"):
            bounded(t, observed, .02, {"R": t / 3}, drive=invalid)
        ####
    ####
####


def test_table_iii_sample_noise_and_bias_steps_keep_their_own_rate() -> None:
    device = catalog["bmi088"]
    chip, study = device.resolve(), device.resolve(STUDY)
    assert chip.sample_period_s == 1 / 200
    assert study.sample_period_s == 1 / 100
    assert device.describe(STUDY)["output_rate"].default == 100
    assert device.describe(STUDY)["output_rate"].evidence == "reported"
    assert study.metadata and study.metadata.revision == "bmi088-huang-2023-table-iii-walk"
    for axis, scale, r, q in (
        (study.config.gyroscope, radians(1), [3.8866e-3, 5.1568e-3, 3.5692e-3], [1.1854e-11, 3.4589e-12, 4.9890e-12]),
        (study.config.accelerometer, 1., [4.8645e-4, 5.3906e-4, 5.6213e-4], [7.5947e-13, 8.4433e-13, 9.7850e-13]),
    ):
        covariance = density_covariance(axis)
        np.testing.assert_allclose(covariance / (study.sample_period_s * scale**2), np.diag(r), rtol=1e-12)
        np.testing.assert_allclose((np.array(axis.bias_random_walk_density) / scale)**2 * study.sample_period_s, q)
        assert not np.any(axis.bias_std) and not np.any(axis.flicker_bias_std)
    ####
    for name in ("bmi088", "livox_avia", "livox_horizon"):
        original = catalog[name].resolve()
        assert original.sample_period_s == chip.sample_period_s
        assert not np.any(original.config.gyroscope.bias_random_walk_density)
        np.testing.assert_allclose(density_covariance(original.config.gyroscope), np.eye(3) * radians(.014)**2)
    ####
####


def test_study_replay_retains_the_residual_and_window_limit() -> None:
    rows = list(board_readings())
    for sensor in ("gyro", "accel"):
        figure = figure_comparison("bmi088", STUDY, sensor=sensor)
        assert figure
        for axis, trace in figure.axes.items():
            selected = [r for r in rows if (r.sensor, r.axis) == (sensor, axis)]
            assert [r.tau_s for r in selected] == list(trace.tau_s)
            np.testing.assert_allclose([r.reading_adev**2 for r in selected], trace.printed_values, rtol=1e-12)
        ####
    ####
    gyro = [r for r in rows if r.sensor == "gyro" and r.axis == "X"]
    final = gyro[-1]
    assert final.whole_windows == 2 and final.recording_s == 12 * 3600
    for row in gyro:
        chip = .014 / sqrt(row.tau_s)
        study = sqrt(3.8866e-3 * .01 / row.tau_s + 1.1854e-11 * row.tau_s / (.01 * 3))
        assert row.reading_over_chip == pytest.approx(sqrt(row.printed_variance) / chip)
        assert row.reading_over_study == pytest.approx(sqrt(row.printed_variance) / study)
    ####
    # The late upturn is resolved at ten windows. The final two-window residual stays visible.
    screened = [r for r in gyro if r.whole_windows >= 10][-1]
    assert abs(np.log10(screened.reading_over_study)) < screened.allowance_decades + .05
    assert screened.reading_over_chip > 1
    assert 1 < final.reading_over_study < final.reading_over_chip
    guide = model_guide("bmi088", STUDY)
    assert guide.extended is None and guide.coverage.physical_run_limit_s is None
    assert guide.coverage.short_check == "Repeat disagreement"
    for label in ("nominal", STUDY):
        repeat, = repeated_studies("bmi088", label)
        trace = repeat.traces["X"]
        assert len(trace.predicted_si) == len(trace.printed_values) == len(trace.tau_s) > 1
        assert trace.tau_s[0] >= catalog["bmi088"].resolve(label).sample_period_s
    ####
####


def test_study_minimum_is_neither_the_last_sample_nor_the_lowest_figure_point() -> None:
    board = catalog["bmi088"].resolve(STUDY)
    expected = .01 * sqrt(3 * 3.8866e-3 / 1.1854e-11)
    for data in predictions(board.config, board.sample_period_s):
        assert data.minima()["Gyro X"] == pytest.approx([expected])
        assert len({v[0] for v in data.minima().values()}) == 6
    ####
    # An averaging interval that ends before the turn cannot show an interior minimum.
    truncated, _ = predictions(board.config, board.sample_period_s, window_s=(.01, 300.))
    assert truncated.minima()["Gyro X"] == []
    for name in ("hg4930ba51", "hg9900"):
        guide = model_guide(name)
        model = guide.selected
        assert guide.extended
        base, _ = predictions(model.config, model.sample_period_s)
        alt, _ = predictions(guide.extended.config, guide.extended.document.sample_period_s)
        assert base.minima()["Gyro X"] == []
        assert np.all(np.diff(base.values["Gyro X"]) < 0)
        minimum, = alt.minima()["Gyro X"]
        k = np.argmin(alt.values["Gyro X"])
        assert 0 < k < len(alt.tau) - 1
        assert alt.tau[k - 1] <= minimum <= alt.tau[k + 1]
        assert alt.values["Gyro X"][-1] > alt.values["Gyro X"][k]
    ####
####


def test_discrete_variances_require_matching_dimensions_and_a_period() -> None:
    reading = [("Shared", "1e-6")]
    for dt in (None, 0., -1., np.inf, np.nan):
        with pytest.raises(ValueError):
            xyz("gyro_k", "(°/s)²", reading, variance_period_s=dt)
        ####
    ####
    with pytest.raises(ValueError):
        xyz("gyro_density", "(m/s²)²", reading, variance_period_s=.01)
    ####
####


def test_stationary_candidates_respect_the_published_board_inputs() -> None:
    rows = list(board_residuals())
    grouped = {(r.sensor, r.axis, r.minimum_windows, r.additional_terms): r for r in rows}
    assert len(rows) == len(grouped)
    assert set(grouped) == {
        (sensor, axis, n, term)
        for sensor in ("gyro", "accel") for axis in "XYZ" for n in (10, 100) for term in ("none", "F", "G", "FG")
    }
    for row in rows:
        baseline = grouped[row.sensor, row.axis, row.minimum_windows, "none"]
        assert row.fixed_white_si == baseline.fixed_white_si and row.fixed_drive_si == baseline.fixed_drive_si
        assert row.first_tau_s < row.training_end_s < row.later_start_s <= row.last_tau_s
        assert row.residuals.max_factor == pytest.approx(10**max(row.train_peak_decades, row.later_peak_decades))
        if row.correlation_s is not None:
            assert row.correlation_s in row.comparable_grid_s
        ####
        assert row.residuals.max_factor >= row.residuals.median_factor >= 1
    ####
    for n in (10, 100):
        trial = grouped["gyro", "Y", n, "FG"]
        # Even with a good fit on the first part of the curve, several
        # correlation times are indistinguishable and the late check fails.
        assert trial.screen_peak_decades < trial.peak_limit_decades < trial.later_peak_decades
        assert len(trial.comparable_grid_s) > 1
        assert trial.screen_peak_decades < grouped["gyro", "Y", n, "none"].screen_peak_decades
    ####
####


def test_scatter_uses_record_geometry_and_independent_paths() -> None:
    readings = list(board_readings())
    runs = 256
    records = list(record_scatter(readings, runs=runs))
    eligible = {(r.sensor, r.axis, r.tau_s) for r in readings if r.tau_s >= 300}
    assert {(r.sensor, r.axis, r.source_tau_s, r.estimator) for r in records} == {
        (*key, method) for key in eligible for method in ("overlapping block means", "non-overlapping means")
    }
    for record in records:
        period = record.native_period_s * record.samples_per_block
        assert abs(record.model_tau_s - record.source_tau_s) <= period / 2
        assert record.model_tau_s == pytest.approx(record.blocks_per_mean * period)
        stride = period if record.estimator == "overlapping block means" else record.model_tau_s
        assert record.stride_s == pytest.approx(stride)
        count = round(record.record_s / period)
        assert record.differences == 1 + (count - 2 * record.blocks_per_mean) // round(stride / period)
        assert record.p025_over_native <= record.median_over_native <= record.p975_over_native
        assert record.runs == runs and 0 <= record.runs_at_or_above_ratio <= runs
        # A quadratic form of Gaussian errors has relative variance at most two.
        # The count of overlapping differences must not enter this standard error.
        assert abs(record.empirical_rms_over_native**2 - 1) <= 6 * sqrt(2 / runs)
    ####
    for method in {r.estimator for r in records}:
        gyro = [r for r in records if r.estimator == method and r.sensor == "gyro"]
        late = max((r for r in gyro if r.axis == "X"), key=lambda r: r.source_tau_s)
        worst = max((r for r in gyro if r.axis == "Y"), key=lambda r: r.reading_over_study)
        assert late.seed == worst.seed
        assert late.p025_over_native < late.reading_over_study < late.p975_over_native
        assert worst.reading_over_study > worst.p975_over_native
        assert worst.runs_at_or_above_ratio / runs < .025
    ####
####


@pytest.mark.parametrize("value", [0., -1., np.nan, np.inf])
def test_fit_rejects_invalid_inputs(value: float) -> None:
    tau = np.geomspace(.1, 1e3)
    observed = .02 / np.sqrt(tau)
    observed[2] = value
    with pytest.raises(ValueError):
        bounded(tau, observed, .01, {"R": tau / 3})
    ####
    with pytest.raises(ValueError):
        bounded(tau, np.ones_like(tau), .01, {"G": np.full_like(tau, value)})
    ####
####
