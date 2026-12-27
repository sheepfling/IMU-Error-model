"""Verify every advertised run choice, including the deliberate exceptions."""

from collections import Counter
import csv
from io import StringIO
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pytest

from imu_error_model.qualification import stress_case
from research.bundle import write_bundle
from research.ingestion import review
from research.lidar.xsens_sensitivity import DEVICE, diagnostic, minimax
from research.run_review import _examples


def test_run_choices(tmp_path: Path) -> None:
    checked = review()
    with ZipFile(write_bundle(checked, tmp_path / "review.zip")) as archive:
        decisions = list(csv.DictReader(StringIO(archive.read("run-use.csv").decode())))
        windows = list(csv.DictReader(StringIO(archive.read("run-windows.csv").decode())))
    ####
    assert Counter((r["device"], r["profile"]) for r in decisions) == Counter(checked.profiles.keys())
    assert Counter(r["long_use"] for r in decisions) == {
        "reference only": 2,
        "configured dynamics": 49,
        "opt-in sensitivity only": 77,
        "noise isolation only": 32,
        "incomplete dynamics": 1,
    }
    for row in decisions:
        if row["long_use"] == "noise isolation only":
            assert row["separate_profile"] == row["device"] + "/nominal"
            assert not row["six_axis_dynamic_cases"]
        ####
        if row["long_use"] == "incomplete dynamics":
            assert row["device"] == DEVICE and row["missing_dynamic_axes"].endswith("stress_case: accel X")
        ####
    ####
    assert len(windows) == 4794
    assert all(not w["physical_run_limit_s"] for w in windows)
    assert all(
        not w["observed_over_continuous_model"]
        for w in windows
        if w["figure_check"] in ("gap", "outside", "case_limit")
    )
    assert not any(w["source_url"] for w in windows if w["device"] == "ideal")
    assert all(not (w["kind"] == "window_fit" and w["requested_s"] == "86400") for w in windows)
    assert all(float(w["integral_sigma"]) == 0 for w in windows if w["device"] == "ideal")
    case = stress_case(DEVICE)
    assert case
    profile = checked.profiles[DEVICE, "nominal"]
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
    assert record["physical_run_limit_s"] is None and len(record["tau_s"]) == 143
    assert all(record["fits"][f"prefix_{p}"]["walk_si"] < 1e-12 for p in (65, 75, 85))
    assert record["fits"]["all"]["peak_decades"] == pytest.approx(0.1162574, abs=1e-6)
    assert record["velocity_error_x"][-1]["trial_sigma_m_s"] == pytest.approx(43.69, abs=0.01)
    assert stress_case(DEVICE) == case
####


def test_run_integral_roundoff() -> None:
    from research.run_review import _inspect

    record = review().profiles["ADIS16477-1", "nominal"].model_copy(deep=True)
    case = stress_case("ADIS16477-1")
    assert case
    sample = case.examples[-1]

    def perturb(change: float) -> None:
        values = tuple(x * (1 + change) for x in sample.scenario_accel_m_s)
        modified = sample.model_copy(update={"scenario_accel_m_s": values})
        record.comparison.opt_in["stress_case"] = case.model_copy(update={"examples": (*case.examples[:-1], modified)})
        _inspect(record, [])
    ####

    perturb(1.2e-9)
    with pytest.raises(ValueError, match="scenario_accel_m_s"):
        perturb(1e-6)
    ####
####
