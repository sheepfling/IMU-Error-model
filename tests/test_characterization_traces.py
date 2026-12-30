"""Regression anchors for the offline source traces, independent of PDF tooling."""

import json
from pathlib import Path

import numpy as np
import pytest
from pydantic import ValidationError

from examples.catalog.family_studies import family_data, ffi_readings, ffi_screen
from imu_catalog import catalog
from imu_catalog.qualification import run_scenario
from research.allan.capture import ffi_records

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


def test_ffi_minute_plots_preserve_elapsed_time_and_axis_ranges() -> None:

    runs = json.loads((DATA / "data/hg1930_runs.json").read_bytes())
    plots = runs["minute_plots"]
    assert runs["printed_estimates"]["gyroscope"]["arw_deg_per_sqrt_h"] == [0.069, 0.092, 0.60]
    assert runs["printed_estimates"]["accelerometer"]["vrw_m_s_per_sqrt_h"] == [0.28, 0.14, 0.19]
    study = family_data()[-1]
    assert study["record_hours"] is None and study["tested_suffix"] is None
    windows = study["static_windows"]
    assert windows["plotted_end_minutes"] == 427 * (2500 / 434)
    assert [p["pdf_page"] for p in plots["panels"]] == [109, 109, 110, 117, 118, 118]
    for panel, row in zip(plots["panels"], windows["rows"], strict=True):
        assert panel["figure"] == row["figure"] and panel["axis"] == row["axis"]
        assert len(panel["columns"]) == 428
        assert all(c and 0 <= min(c) <= max(c) <= 342 for c in panel["columns"])
        assert row["early"][0] < row["early"][1] and row["late"][0] < row["late"][1]
    ####
    np.testing.assert_allclose(windows["rows"][0]["change"], [0.11111111, 0.16257310])
    np.testing.assert_allclose(windows["rows"][3]["change"], [-0.01016082, -0.00694444], atol=1e-8)
    assert windows["rows"][4]["change"][0] < 0 < windows["rows"][4]["change"][1]
####


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("figure", "3.143"), ("pdf_page", 111), ("channel", "Accelerometer"),
        ("x_unit", "s"), ("unit", "°/s"), ("log_axes", False), ("pre_sum_s", True),
        ("sha256", "0" * 64), ("device", "hg4930"), ("pre_sum_s", 2),
    ],
)
def test_ffi_rejects_misidentified_or_rescaled_gyro(key: str, value: object) -> None:
    gyro = next(t for t in TRACES if t["device"] == "hg1930" and t["channel"] == "Gyroscope")
    with pytest.raises(ValidationError):
        ffi_readings({**gyro, key: value})
    ####
####


@pytest.mark.parametrize("path", [[], [[1, 0]], [[-1, 1]], [[1, float("inf")]], [[1, True]], [[1, 2, 3]]])
def test_ffi_rejects_invalid_source_paths(path: object) -> None:
    figure = next(t for t in TRACES if t["device"] == "hg1930")
    with pytest.raises(ValidationError):
        ffi_readings({**figure, "series": {**figure["series"], "X": path}})
    ####
####


def test_ffi_requires_two_distinct_channels_and_all_axes() -> None:
    panels = [t for t in TRACES if t["device"] == "hg1930"]
    with pytest.raises(ValueError):
        ffi_records.channels([*panels, panels[0]])
    ####
    with pytest.raises(ValidationError):
        ffi_readings({**panels[0], "series": {a: panels[0]["series"][a] for a in "XY"}})
    ####
    assert ffi_records.channels(panels) == ffi_records.channels(panels[::-1])
####


def test_ffi_transfer_checks_the_actual_grade_configurations_separately() -> None:

    study = next(row for row in family_data() if row["family"] == "hg1930")
    chosen = {name: panel.selected() for name, panel in ffi_records.channels(study["figures"]).items()}
    for sensor, readings in chosen.items():
        assert len(readings) == 42
        figure = next(f for f in study["figures"] if f["channel"].lower() == sensor)
        for reading in readings:
            t, y = figure["series"][reading.axis][reading.point_index]
            if sensor == "gyroscope":
                t, y = t * 3600, np.deg2rad(y) / 3600
            ####
            np.testing.assert_allclose([reading.tau_s, reading.deviation_si], [t, y])
        ####
    ####
    for device in ("hg1930aa50", "hg1930ba50", "hg1930ca50"):
        for profile in ("nominal", "standard"):
            base = catalog[device].resolve(profile).config
            case = run_scenario(device, profile)
            assert case and case.kind == "family" and case.allan_window_s is None
            result = ffi_screen(chosen, base, case.document)
            for sensor, models in result.items():
                split = sensor == "gyroscope" and profile == "standard" and device != "hg1930aa50"
                assert {r["model_axes"] for r in models["profile"]} == ({"X", "YZ"} if split else {"XYZ"})
                for original, proxy in zip(models["profile"], models["family_proxy"], strict=True):
                    ids = original["selected_indices"]
                    assert ids == proxy["selected_indices"] and len(ids) == 7
                    assert {chosen[sensor][i].axis for i in ids} == {original["observed_axis"]}
                    if original["window"] == "from_100s":
                        assert all(100 <= chosen[sensor][i].tau_s < 4200 for i in ids)
                        assert (proxy["log10_rms"] < original["log10_rms"]) == (sensor == "accelerometer")
                    ####
                ####
            ####
        ####
    ####
####
