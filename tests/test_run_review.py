"""Verify every advertised run choice, including the deliberate exceptions."""

from collections import Counter

import numpy as np
import pytest

from imu_catalog.qualification import RunScenario, stress_case
from imu_catalog.qualification.analytical import prediction
from imu_catalog.qualification.transitions import native_moments
from research.ingestion import Review, review
from research.lidar.xsens_sensitivity import DEVICE, diagnostic, minimax
from research.run_export import decision_row
from research.run_review import WINDOWS, RunReview, _examples, audit, inspect_profile


@pytest.fixture(scope="module")
def accepted() -> Review:
    return review()
####


@pytest.fixture(scope="module")
def reviewed_runs(accepted: Review) -> RunReview:
    return audit(accepted)
####


def test_every_offering_has_a_consistent_disposition(accepted: Review, reviewed_runs: RunReview) -> None:
    assert Counter(r.key for r in reviewed_runs.decisions) == Counter(accepted.profiles.keys())
    for row in reviewed_runs.decisions:
        selection = row.record.comparison
        if selection.long_option == "reference":
            assert row.long_use == "reference only" and row.guide is None
        elif selection.long_option == "isolation":
            assert row.long_use == "noise isolation only"
            assert row.separate_profile == row.key[0] + "/nominal"
            assert not row.dynamic_cases
        elif "configured" in row.dynamic_cases:
            assert row.long_use == "configured dynamics"
        else:
            assert row.long_use == "opt-in sensitivity only" and row.dynamic_cases
        ####
        if row.key[1] == "nominal" and row.guide:
            assert selection.growth_roles()
        ####
    ####
    trial = next(r for r in reviewed_runs.decisions if r.key == (DEVICE, "nominal"))
    assert trial.record.comparison.growth_roles() == ("walk_case",)
    assert "accel X" in trial.gaps["stress_case"]
####


def test_assumed_donor_is_not_a_measured_source(reviewed_runs: RunReview) -> None:
    row = next(d for d in reviewed_runs.decisions if d.key == ("cat_3338538", "nominal"))
    assert row.record.evidence.input_device == "trimble_gs520"
    assert row.guide and row.guide.coverage.source_device is None
    assert decision_row(row)["source_device"] is None
####


def test_native_grid_covers_each_role_and_no_others(accepted: Review, reviewed_runs: RunReview) -> None:
    groups = Counter(
        (p.key.device, p.key.profile, p.key.role, p.key.requested_s, p.key.sensor, p.axis)
        for p in reviewed_runs.projections
    )
    expected = set()
    for key, record in accepted.profiles.items():
        schedules: dict[str, tuple[int, ...]] = {"configured": WINDOWS}
        for role, case in record.comparison.opt_in.items():
            if isinstance(case, RunScenario):
                schedules[role] = tuple(t for t in WINDOWS if not case.allan_window_s or t <= case.allan_window_s[1])
            ####
        ####
        expected.update((*key, role, t, sensor, axis) for role, times in schedules.items()
                        for t in times for sensor in ("gyro", "accel") for axis in "XYZ")
    ####
    assert groups == Counter(expected)
####


def test_independent_startup_and_source_gaps(reviewed_runs: RunReview) -> None:
    for row in reviewed_runs.projections:
        assert row.physical_run_limit_s is None
        assert row.integral_sigma**2 == pytest.approx(
            row.known_startup_sigma**2 + (row.independent_startup_sigma_si * row.elapsed_s)**2, rel=1e-10, abs=0.
        )
        if row.point and row.point.status in {"gap", "outside", "case_limit"}:
            assert not row.point.observed_over_model
        ####
        if row.key.device == "ideal":
            assert not row.source_url and row.startup_variance_fraction is None
            assert row.integral_sigma == row.allan_deviation == 0
        ####
    ####
####


def test_agreements_follow_original_axis_identity(reviewed_runs: RunReview) -> None:
    traces = Counter((r.device, r.profile, r.sensor, r.axis) for r in reviewed_runs.agreement)
    expected = set()
    for decision in reviewed_runs.decisions:
        guide = decision.guide
        if guide:
            for sensor, evidence in (("gyro", guide.gyro), ("accel", guide.accel)):
                labels = evidence.figure.axes.keys() if evidence.figure else (None,)
                expected.update((*decision.key, sensor, label) for label in labels)
            ####
        ####
    ####
    assert traces == Counter(expected)
    for row in reviewed_runs.agreement:
        assert row.physical_run_limit_s is None
        if row.status != "primary":
            assert not row.selected and not row.extended
        ####
    ####
####


def test_reject_stale_window_or_covariance(accepted: Review) -> None:
    case = stress_case(DEVICE)
    assert case
    profile = accepted.profiles[DEVICE, "nominal"]
    with pytest.raises(ValueError, match="covariance"):
        _examples(profile, case.model_copy(update={"changes_white_input": False}))
    ####
    with pytest.raises(ValueError, match="elapsed"):
        _examples(profile, case.model_copy(update={"examples": case.examples[::-1]}))
    ####
####


def test_recover_white_and_walk() -> None:
    t = np.geomspace(0.1, 1000.0, 60)
    for n, k in ((0.001, 0.00001), (0.3, 0.0)):
        y = np.sqrt(n**2 / t + k**2 * t / 3)
        assert minimax(t, y) == pytest.approx((n, k), abs=1e-9)
    ####
    with pytest.raises(ValueError):
        minimax(t[::-1], y)
    ####
####


def test_xsens_trial_stays_separate() -> None:
    case = stress_case(DEVICE)
    assert case
    record, trial = diagnostic()
    assert trial.gyroscope == case.document.gyroscope and not trial.metadata.active
    assert record.physical_run_limit_s is None
    assert len(record.tau_s) == len(record.observed_m_s2)
    assert all(record.fits[f"prefix_{p}"].walk_si < 1e-12 for p in (65, 75, 85))
    modeled = np.asarray(prediction(trial, "accel", "X", record.tau_s))
    peak = np.max(np.abs(np.log10(modeled / record.observed_m_s2)))
    assert record.fits["all"].peak_decades == pytest.approx(peak)
    assert record.fits["all"].walk_si > 0
    for row in record.velocity_error_x:
        count = round(row.elapsed_s / trial.sample_period_s)
        expected = native_moments(trial.accelerometer, trial.sample_period_s, count)
        assert row.trial_sigma_m_s == pytest.approx(expected.integral_sigma[0])
    ####
    assert trial.accelerometer.noise_covariance is not None
    assert case.document.accelerometer.noise_covariance is not None
    assert trial.accelerometer.noise_covariance[1:] == case.document.accelerometer.noise_covariance[1:]
    assert type(trial).model_validate_json(trial.model_dump_json()) == trial
    assert stress_case(DEVICE) == case
####


def test_run_integral_roundoff(accepted: Review) -> None:
    record = accepted.profiles["ADIS16477-1", "nominal"]
    case = stress_case("ADIS16477-1")
    assert case
    sample = case.examples[-1]

    def perturb(change: float) -> None:
        values = tuple(x * (1 + change) for x in sample.scenario_accel_m_s)
        modified = sample.model_copy(update={"scenario_accel_m_s": values})
        changed = case.model_copy(update={"examples": (*case.examples[:-1], modified)})
        review = record.comparison.model_copy(update={"opt_in": record.comparison.opt_in | {"stress_case": changed}})
        inspect_profile(record.model_copy(update={"comparison": review}))
    ####

    perturb(1.2e-9)
    with pytest.raises(ValueError, match="integral"):
        perturb(1e-6)
    ####
####
