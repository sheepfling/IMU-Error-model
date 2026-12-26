"""Regression anchors for the offline source traces, independent of PDF tooling."""

import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "research/evidence"
TRACES = json.loads((DATA / "data/traces.json").read_text(encoding="utf-8"))


def test_signed_thermal_curves() -> None:
    checks = json.loads((ROOT / "examples/imu_profiles/archive_checks.json").read_text(encoding="utf-8"))
    adi = [t for t in TRACES if t["device"].startswith("ADIS")]
    assert len(adi) == 22
    assert sum(t["linear_fit"] is not None for t in adi) == 14
    for row in adi:
        doc = checks[row["url"].split("#")[0]]
        assert doc["sha256"] == row["sha256"] and doc["edition"] == row["edition"]
        assert row["url"].endswith(f"#page={row['pdf_page']}")
        assert row["half_stroke"]["units"] == "axis units"
        x, y = np.array(row["series"]["Mean"]).T
        assert min(x) < -20 and max(x) > 60
        if row["unit"] == "°/s":
            assert row["linear_fit"] is None and row["channel"] == "Gyroscope"
            continue
        ####
        assert row["unit"] == "%"
        order = np.argsort(x)
        t = np.arange(-20, 61, 5)
        mean = np.interp(t, x[order], y[order]) * 10000
        slope = np.dot(t - t.mean(), mean - mean.mean()) / np.sum((t - t.mean()) ** 2)
        fit = row["linear_fit"]
        np.testing.assert_allclose(fit["slope_ppm_per_c"], slope, atol=0.00051)
        predicted = fit["intercept_ppm_at_25"] + fit["slope_ppm_per_c"] * (t - 25)
        np.testing.assert_allclose(fit["rms_residual_ppm"], np.sqrt(np.mean((mean - predicted) ** 2)), atol=0.01)
    ####
    assert [round(t["linear_fit"]["slope_ppm_per_c"], 1) for t in adi if t["device"].startswith("ADIS16475")] == [
        5.3,
        10.6,
        8.8,
    ]
    assert {t["sweep"] for t in adi if t["device"] == "ADIS16505"} == {"Cold to hot", "Hot to cold"}
####


def test_ffi_family_only_original_units() -> None:
    study = json.loads((DATA / "data/hg1930_runs.json").read_text(encoding="utf-8"))
    assert study["tested_suffix"] is None
    assert len(study["records"]) == 5
    assert study["records"][0][1] == 9.9681
    assert study["records"][-1][-1] == [0.0058, 0.0043, 0.0043]
    accel, gyro = [t for t in TRACES if t["device"] == "hg1930"]
    for row in (gyro, accel):
        assert set(row["series"]) == set("XYZ")
        assert row["sha256"] == study["sha256"]
        assert row["half_stroke"]["units"] == "decades"
        assert row["pre_sum_s"] == 1
        assert row["log_axes"]
        assert all(np.all(np.asarray(points) > 0) for points in row["series"].values())
    ####
    assert (gyro["x_unit"], gyro["unit"]) == ("h", "°/h")
    assert (accel["x_unit"], accel["unit"]) == ("s", "m/s²")
    np.testing.assert_allclose(np.array(gyro["series"]["X"])[[0, -1], 0] * 3600, [1, 4560], rtol=0.03)
    np.testing.assert_allclose(np.array(accel["series"]["X"])[[0, -1], 0], [1, 4560], rtol=0.03)
####
