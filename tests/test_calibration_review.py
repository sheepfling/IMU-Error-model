"""Check evidence, profile selection and unit conversion independently of the website."""

import csv
from pathlib import Path

import numpy as np

from examples.calibration import qualification
from imu_error_model import AxisConfig, catalog
from imu_error_model.distortions import apply_distortions
from imu_error_model.thermal import ThermalState


def test_calibration_matrix() -> None:
    data = qualification()
    assert len(data) == 41
    assert sum(map(len, data.values())) == 80
    assert "hg4930as36" not in data
    path = Path(__file__).resolve().parents[1] / "research/evidence/results/calibration.csv"
    with path.open(encoding="utf-8") as stream:
        saved = list(csv.DictReader(stream))
    ####
    expected = []
    for device, entries in data.items():
        for profile, rows in entries.items():
            config = catalog[device].resolve(profile).config
            for axis in (config.gyroscope, config.accelerometer):
                assert axis.misalignment_covariance is None and axis.misalignment_std == 0
            ####
            for item in rows:
                assert item.url.startswith("https://")
                if item.stimulus:
                    assert item.negative_error is not None and item.positive_error is not None
                    magnitude = item.value / (100 if item.unit == "%" else 1_000_000)
                    error = magnitude * (np.deg2rad(1) if item.channel == "Gyro" else 9.80665)
                    np.testing.assert_allclose([item.negative_error, item.positive_error], [-error, error])
                else:
                    assert item.negative_error is None and item.positive_error is None
                ####
                expected.append(dict(device=device, profile=profile, **item.model_dump()))
            ####
        ####
    ####
    assert len(expected) == len(saved) == 605
    for current, record in zip(expected, saved, strict=True):
        for key, value in current.items():
            if isinstance(value, float):
                np.testing.assert_allclose(float(record[key]), value, rtol=1e-9)
            else:
                assert record[key] == (value or "")
            ####
        ####
    ####
####


def test_grade_and_channel() -> None:
    data = qualification()
    ca = data["hg4930ca51"]
    assert [r.value for r in ca["nominal"]] == [100, 70, 100, 100, 375, 375, 0.5]
    assert [r.value for r in ca["ten_year"]] == [600, 600, 500, 100, 500, 750, 50]
    assert ca["nominal"][0].quantity == "Scale repeatability"
    assert ca["nominal"][1].quantity == "Scale accuracy"
    assert data["hg1930ca50"]["standard"][-1].normalized == 0.0005
    for name in ("sbg_pulse_80", "sbg_pulse_80_oem"):
        assert [r.value for r in data[name]["nominal"]] == [150, 40, 40, 0.5, 0.3, 0.1]
    ####
    assert data["sbg_pulse_40"]["nominal"][0].value == 1000
    assert data["sbg_pulse_40_v2"]["nominal"][0].value == 500
    assert all(r.stimulus is None for r in data["hg9900"]["nominal"])
####


def test_radial_response_is_not_a_linear_fit_residual() -> None:
    data = qualification()
    for name, reported in [("ADIS16576-2", [0.035, 0.45]), ("ADIS16576-3", [0.04, 0.5])]:
        rows = [r for r in data[name]["nominal"] if r.channel == "Gyro" and r.quantity == "Linearity error"]
        assert [r.value for r in rows] == reported
        axis = catalog[name].resolve().config.gyroscope
        assert axis.nonlinear_factor == 0 and axis.measurement_range
        trial = AxisConfig(measurement_range=axis.measurement_range, nonlinear_factor=rows[1].normalized)
        vector = np.array([0.5 * axis.measurement_range, 0.0, 0.0])
        error = apply_distortions(vector, trial, ThermalState()) - vector
        fractional = error[0] / axis.measurement_range
        np.testing.assert_allclose(fractional, rows[1].normalized / 8)
        assert not np.isclose(fractional, rows[0].normalized)
    ####
####


def test_isolated_calibration_hypotheses() -> None:
    gains = angles = residuals = 0
    for name, profiles in qualification().items():
        for profile, rows in profiles.items():
            config = catalog[name].resolve(profile).config
            assert config.accelerometer.calibration is None and config.gyroscope.calibration is None
            for row in rows:
                if row.quantity == "Scale repeatability":
                    gains += 1
                    assert "1σ" in row.condition and row.trial_gain_sigma == row.normalized
                    rate = np.deg2rad(1) if row.channel == "Gyro" else 9.80665
                    assert row.trial_x_rate_std_si is not None
                    np.testing.assert_allclose(row.trial_x_rate_std_si, rate * row.normalized)
                else:
                    assert row.trial_gain_sigma is None and row.trial_x_rate_std_si is None
                ####
                if row.trial_y_per_x is not None:
                    angles += 1
                    assert row.quantity in {"Non-orthogonality", "Orthogonality", "Axis to axis"}
                    np.testing.assert_allclose(row.trial_y_per_x, -np.sin(row.normalized))
                ####
                if row.disposition == "Insufficient signed data":
                    residuals += 1
                    assert row.candidate_field == "quadratic_factor, cubic_factor"
                ####
            ####
        ####
    ####
    assert (gains, angles, residuals) == (99, 98, 194)
####


def test_adi_revision_and_conditions() -> None:
    data = qualification()
    for name, suffix, fs in [("ADIS16475-1","D · p. 3",0.2), ("ADIS16477-3","E · p. 4",0.25)]:
        rows = data[name]["nominal"]
        assert all(row.source.endswith(suffix) for row in rows)
        assert [r.value for r in rows if r.quantity == "Nonlinearity" and r.channel == "Gyro"] == [fs]
    ####
    assert [r.value for r in data["ADIS16475-1"]["nominal"] if "±8 g" in r.condition] == [0.5, 1.5]
    assert not any(r.trial_gain_sigma for r in data["ADIS16470"]["nominal"])
    assert any("thermal hysteresis" in r.interpretation for r in data["ADIS16576-2"]["nominal"])
####
