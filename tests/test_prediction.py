"""Leakage checks, directional errors and reproducibility of the forecasting review."""

from collections import Counter, defaultdict
import csv
from dataclasses import replace
import json
from math import sqrt
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pytest

from imu_catalog import DeviceKind, catalog
from imu_catalog.qualification import figure_comparison, instrument_class
from imu_catalog.qualification.comparison import LOG_TOLERANCE
from research.allan.validation import forecast as f
from research.allan.validation import holdout as h
from research.allan.validation import stream_fits
from research.allan.capture.field_units import digitize
from research.allan.validation.drift import interval
from research.allan.validation.panels import checks
from research.allan.validation.forecast_scores import Score, band, late_band, scores, summaries
from research.prediction import build


def test_named_source_blocks_and_deliberate_exclusions() -> None:
    data = h.sources()
    traces, skipped = data.traces, data.excluded
    included = {(tr.inputs.device, tr.inputs.sensor, tr.inputs.axis) for tr in traces}
    assert len(included) == len(traces)
    excluded = {(row.device, row.sensor, row.axis) for row in skipped}
    assert len(excluded) == len(skipped) and not included.intersection(excluded)
    expected = set()
    for device in catalog:
        if catalog[device].identity.kind == DeviceKind.HARDWARE:
            for sensor in ("gyro", "accel"):
                source = figure_comparison(device, sensor="gyro" if sensor == "gyro" else "accel")
                if source is None or source.provisional:
                    expected.add((device, sensor, None))
                else:
                    expected.update((device, sensor, axis) for axis in source.axes)
                ####
            ####
        ####
    ####
    assert included | excluded == expected
    assert any(r.device == "sbg_pulse_40" and r.reason == "provisional" for r in skipped)
    assert all(tr.inputs.device != "sbg_pulse_40" for tr in traces)
    active = {tr.inputs.device: tr.inputs.group for tr in traces}
    assert active["ADIS16475-1"] == active["ADIS16477-2"]
    assert active["sbg_pulse_80"] == active["sbg_pulse_80_oem"]
    assert active["ADIS16500"] == active["ADIS16507-3"]
    assert all(max(p.t for p in tr.points) <= min(86400, (tr.record_s or 172800) / 2) for tr in traces)
    late = [tr for tr in traces if tr.points[-1].t >= 43200]
    assert any(tr.inputs.device == "icm_20948" for tr in late)
    for tr in traces:
        assert tr.points and all(a.t < b.t for a, b in zip(tr.points, tr.points[1:]))
        assert not set(tr.citation.omitted_times_s).intersection(p.t for p in tr.points)
    ####
####


def test_field_early_fits_cannot_see_later_values_or_reported_calibration() -> None:
    pytest.importorskip("scipy")
    data = digitize()
    source = data.boxi["cpt7"]
    old = stream_fits._axis(data, "cpt7", "gyro", "Y")
    # Withhold the modified region from the early fit. Give it a known one-decade vertical offset.
    gyro = source.deviation_si["gyro"]
    y = tuple(10 * v if t >= 100 else v for t, v in zip(source.tau_s, gyro["Y"], strict=True))
    panel = source.event_panel
    signals = panel.deviation_si["gyro"]
    changed = signals | {"Y": tuple(10 * v for v in signals["Y"])}
    altered = source.model_copy(update={
        "deviation_si": source.deviation_si | {"gyro": gyro | {"Y": y}},
        "event_panel": panel.model_copy(update={"deviation_si": panel.deviation_si | {"gyro": changed}}),
        "parameters": tuple(
            p.model_copy(update={"converted_original_si": 10 * p.converted_original_si}) for p in source.parameters
        ),
    })
    new = stream_fits._axis(data.model_copy(update={"boxi": data.boxi | {"cpt7": altered}}), "cpt7", "gyro", "Y")
    assert {r.method for r in old} == {"configured", "growth", "early_fit", "reported_maxima"}
    for a, b in zip(old, new, strict=True):
        if a.method == "reported_maxima":
            assert a.uses_later and b.estimate is not None and a.estimate is not None
            assert b.estimate.r == 10 * a.estimate.r
            assert a.metrics.signed_decades == pytest.approx(b.metrics.signed_decades)
            continue
        ####
        assert b.metrics.signed_decades == pytest.approx(a.metrics.signed_decades - 1)
        assert not b.uses_later
        if b.method == "early_fit":
            assert b.train_before_s is not None and b.train_last_s is not None
            assert b.train_last_s < b.train_before_s <= b.metrics.first_s
            assert a.estimate == b.estimate and a.train_rms_decades == b.train_rms_decades
        ####
    ####
    assert stream_fits.summary(old)[0].axes == 1
    with pytest.raises(ValueError, match="different predictions"):
        stream_fits.summary([old[0], new[0]])
    ####
####




@pytest.fixture(scope="module")
def split() -> f.ForecastTrace:
    """One actual trace with readings on both sides of each prefix."""
    pytest.importorskip("scipy")
    trace = next(t for t in h.sources().traces if t.inputs.key == "ADIS16500/gyro/X")
    return h.predict(trace, [])
####


@pytest.mark.parametrize("cutoff", [100, 1000])
def test_forecasts_cannot_see_held_out_readings_or_future_extent(split: f.ForecastTrace, cutoff: int) -> None:
    def alter(p: f.Point) -> f.Point:
        return p if p.t <= cutoff else f.Point(p.t, 10 * p.y, 8 * p.y, 11 * p.y, 0.1)
    ####

    changed = replace(split.trace, points=tuple(map(alter, split.trace.points)))
    other = h.predict(changed, []).methods
    short = h.predict(replace(changed, points=changed.points[:-1]), []).methods
    trials = {
        k: r for k, r in split.methods.items()
        if isinstance(r.basis, (f.Selected, f.Prefix, f.Anchor)) and r.basis.cutoff_s == cutoff
    }
    assert {f"prefix_{cutoff}", f"prefix_{cutoff}_FR", f"prefix_{cutoff}_NFR"} <= trials.keys()
    if cutoff == 1000:
        assert any(isinstance(r.basis, f.Anchor) for r in trials.values())
    ####
    for key, original in trials.items():
        assert original == other[key]
        assert short[key].basis == original.basis
        assert short[key].prediction_si == original.prediction_si[:-1]
        assert original.training_last_s is not None
        assert original.training_last_s <= cutoff < min(original.times_s)
    ####
####


def test_exported_arrays_cannot_mutate_scored_forecast(split: f.ForecastTrace) -> None:
    trial = f.Experiment(traces=(split,), excluded=(), library=())
    before = scores(trial)
    payload = f.export_experiment(trial)
    raw = json.loads(json.dumps(payload))
    published = raw["traces"][split.trace.inputs.key]["methods"]
    for name, forecast in split.methods.items():
        assert published[name]["times_s"] == list(forecast.times_s)
        assert published[name]["prediction_si"] == list(forecast.prediction_si)
    ####
    payload["traces"].clear()
    assert scores(trial) == before
####


@pytest.mark.parametrize("case", ["donor", "training", "omission", "mismatch", "nonfinite", "duplicate"])
def test_invalid_forecast_is_rejected_before_scoring(split: f.ForecastTrace, case: str) -> None:
    result = split.methods["prefix_1000"]
    assert isinstance(result.basis, f.Selected)
    if case == "donor":
        control = split.methods["white"]
        bad = replace(control, basis=f.Transfer(
            params=result.basis.params, pool="family", scale="white", white_factor=4.0,
            donors={split.trace.inputs.group: (split.trace.inputs.key,)}, latest_donor_s=split.trace.points[-1].t,
        ))
    elif case == "training":
        bad = replace(result, basis=replace(result.basis, training_last_s=result.times_s[0]))
    elif case == "omission":
        bad = replace(result, times_s=result.times_s[:-1], prediction_si=result.prediction_si[:-1])
    elif case == "mismatch":
        bad = replace(result, prediction_si=result.prediction_si[:-1])
    elif case == "nonfinite":
        bad = replace(result, prediction_si=(float("nan"), *result.prediction_si[1:]))
    else:
        with pytest.raises(ValueError):
            f.Experiment(traces=(split, split), excluded=(), library=())
        ####
        return
    ####
    with pytest.raises(ValueError):
        replace(split, methods={"invalid": bad})
    ####
####


def test_same_family_and_technology_are_separate_and_one_vote_per_source() -> None:
    target = f.Features("A", "gyro", "X", "book-a", "hash-a", instrument_class("ADIS16500"), 1.0, 2.0)

    def source(label: str, coefficient: float) -> f.Donor:
        i = replace(target, device=label, group="book-" + label, source_sha256="hash-" + label)
        return f.Donor(i, f.Estimate(1.0, coefficient, coefficient / 10), 0.02, 1.0, 7200.0)
    ####


    a = source("b", 1.0)
    b = source("c", 9.0)
    leakage = source("a", 1000.0)
    other_class = replace(a, inputs=replace(a.inputs, instrument=instrument_class("hg1700ag58")))
    duplicate = replace(a, inputs=replace(a.inputs, source_sha256=target.source_sha256))
    for donor in (leakage, other_class, duplicate):
        assert h.transfer(target, [donor], "family", "white") is None
        assert h.transfer(target, [donor], "class", "white") is None
    ####
    new_family = replace(a, inputs=replace(a.inputs, instrument=instrument_class("ADIS16470")))
    assert h.transfer(target, [new_family], "class", "white")
    assert not h.transfer(target, [new_family], "family", "white")
    assert not h.transfer(target, [a], "class", "white")
    assert not h.transfer(replace(target, axis="unspecified"), [a], "family", "white")
    assert not h.transfer(replace(target, stability_si=None), [a], "family", "stability")
    assert not h.transfer(replace(target, white_si=5.0), [a], "family", "white")
    result = h.transfer(target, [a, a, a, b, leakage], "family", "white")
    assert result and result.params.f == 5.0 and result.params.r == 0.5
    assert set(result.donors) == {"book-b", "book-c"}
####




def test_metric_direction_intervals_and_block_weights() -> None:
    obs = tuple(f.Point(t, 1.0, 1.0, 1.0, 0.0) for t in (1.0, 10.0, 100.0, 1000.0))
    e = h.errors(obs, np.array([0.25, 4.0, 0.5, 2.0]), None)
    assert e.under_2x == e.over_2x == 1
    assert e.under_1_5x == e.over_1_5x == 2
    assert e.signed_decades == pytest.approx(0.0)
    assert not e.robust_close
    # Neither an agreement nor a clear miss if the source band includes both.
    maybe = h.errors((f.Point(1.0, 1.0, 0.1, 10.0, 0.0),), np.array([5.0]), None)
    assert not maybe.robust_close and not maybe.over_2x
    feature = f.Features("A", "gyro", "X", "a", "hash-a", instrument_class("ADIS16500"), 1.0, 2.0)
    control = f.Forecast(
        basis=f.Control(params=f.Estimate(1.0)), times_s=tuple(p.t for p in obs), prediction_si=(0.25, 4.0, 0.5, 2.0),
    )
    first = Score(
        inputs=feature, method="example", band="all", forecast=control, metrics=e,
        white_rms_decades=1.0, beyond_all_donors=None,
    )
    second = replace(first, inputs=replace(feature, group="b"), metrics=replace(e, rms_decades=0.0))
    summary = next(r for r in summaries([first] * 5 + [second]) if r.sensor == "both")
    assert summary.rms_decades == pytest.approx(e.rms_decades / sqrt(2))
    assert summary.omit_one_rms_min == 0.0 and summary.omit_one_rms_max == pytest.approx(
        e.rms_decades, rel=1e-14
    )
    assert summary.under_2x_count == summary.over_2x_count == 6
    assert summary.under_2x_fraction == summary.over_2x_fraction == 0.25
    assert band(7200) == "7200_to_86400" and late_band(14400) == "4h_to_8h"
    assert late_band(86400) == "12h_to_24h"
    with pytest.raises(ValueError):
        late_band(7199)
    ####
    with pytest.raises(ValueError):
        band(86401)
    ####
####




def test_real_solver_reproduces_known_continuous_coefficients() -> None:
    pytest.importorskip("scipy")
    times = np.geomspace(0.01, 20000.0, 65)
    truth = f.Estimate(0.0004, 0.00003, 0.000001)
    y = truth.predict(times)
    obs = tuple(f.Point(float(t), float(v), float(v), float(v), 0.0) for t, v in zip(times, y, strict=True))
    fitted = h.fit(obs, truth.n, None, "FR")
    assert fitted.rms_decades < 1e-7
    np.testing.assert_allclose(fitted.params.predict(times), y, rtol=1e-6)
    with pytest.raises(ValueError):
        h.fit(obs, truth.n, None, "NFR")
    ####
####




def test_panel_checks_do_not_invent_grade_or_axis_matches() -> None:
    pytest.importorskip("scipy")
    rows = checks()
    assert rows and all(r["training_last_s"] <= r["cutoff_s"] < r["first_s"] for r in rows)
    other = [r for r in rows if r["target"] == "other"]
    assert {r["device"] for r in other} == {"ADIS16470", "bmi088", "ICM-42688-P", "icm_20948", "HG1700"}
    assert all(r["panel"] != r["training_panel"] for r in other)
    assert all(r["target"] == "other" and r["device"] == "HG1700" for r in rows if r["full_source_k"])
    for study, direction in (("Hou", -1), ("Yi", 1)):
        pooled = [
            r["signed_decades"]
            for r in other
            if r["device"] == "HG1700"
            and r["training_panel"] == study
            and r["sensor"] == "accel"
            and r["method"] == "NFR"
        ]
        assert len(pooled) == 3 and np.median(pooled) * direction > 0
    ####
####




def test_intersection_of_walk_constraints_retains_incompatible_readings() -> None:
    # For q=2, zero other noise and tau=3 s and 12 s, deviations are 2 and 4.
    a = f.Point(3.0, 2.0, 2.0, 2.0, 0.0)
    b = f.Point(12.0, 4.0, 4.0, 4.0, 0.0)
    limits = interval((a, b), np.zeros(2), 2.0, robust=True)
    assert limits.feasible and limits.compatible
    assert limits.required_min_si == pytest.approx(2 / 10**0.15)
    assert limits.allowed_max_si == pytest.approx(2 * 10**0.15)
    impossible = interval((a, f.Point(12.0, 12.0, 12.0, 12.0, 0.0)), np.zeros(2), 2.0, robust=False)
    assert not impossible.feasible and not impossible.compatible
    assert impossible.lower_at_s == 12.0 and impossible.upper_at_s == 3.0
    too_high = interval((a,), np.array([10.0]), 0.0, robust=False)
    assert too_high.non_walk_already_high and too_high.allowed_max_si is None
    wide = (replace(a, low=0.5, high=6.0),)
    assert interval(wide, np.zeros(1), 2.0, robust=False).compatible
    assert not interval(wide, np.zeros(1), 2.0, robust=True).feasible
    for invalid in (-1.0, float("nan")):
        with pytest.raises(ValueError):
            interval((a,), np.zeros(1), invalid, robust=True)
        ####
        with pytest.raises(ValueError):
            f.Point(100.0, 0.5, 1.0, 2.0, invalid)
        ####
    ####
####




@pytest.fixture(scope="module")
def target(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Generate the complete prediction package once for independent export checks."""
    pytest.importorskip("scipy")
    return build(tmp_path_factory.mktemp("predictions"))
####


def _read(target: Path, name: str) -> list[dict[str, str]]:
    """Read CSV values under their public column names, retaining empty cells as empty strings."""
    with (target / f"{name}.csv").open(encoding="utf-8") as stream:
        return list(csv.DictReader(stream))
    ####
####


def test_prediction_archive_contains_its_inputs_and_external_checks(target: Path) -> None:
    with ZipFile(target / "prediction.zip") as archive:
        assert "methods.md" in archive.namelist()
        assert "archive_register.csv" in archive.namelist()
        assert "archive_needed.csv" in archive.namelist()
        assert _read(target, "archive_needed") == [row for row in _read(target, "archive_register") if row["action"]]
        assert all(archive.read(name) == (target / name).read_bytes() for name in archive.namelist())
        assert "field-notes.md" in archive.namelist()
        event = json.loads(archive.read("event-test.json"))
        assert event["record_s"] is None
        assert set(event["other_streams"]) == {"cpt7","alphasense","livox"}
        assert json.loads(archive.read("field-sources.json"))["boxi"]["cpt7"]["devices"] == []
    ####
####


def test_ring_laser_cases_cover_each_requested_hour_without_qualification(target: Path) -> None:
    ring = _read(target, "ring-laser")
    assert ring and all(not row["physical_run_limit_s"] for row in ring)
    hours: dict[tuple[str, ...], set[int]] = defaultdict(set)
    for row in ring:
        key = tuple(row[k] for k in ("device", "profile", "sensor", "axis", "role"))
        hours[key].add(int(row["requested_h"]))
    ####
    assert all(points == {2, 4, 8, 12, 24} for points in hours.values())
    assert all(not x["physical_run_limit_s"] for x in _read(target, "field-checks"))
####


def test_field_limits_cover_feasible_forecasts_at_both_extremes(target: Path) -> None:
    forecasts = _read(target, "field-forecasts")
    assert forecasts and all(int(row["count"]) > 0 and not row["physical_run_limit_s"] for row in forecasts)
    assert all((r["uses_later"] == "True") == (r["method"] == "reported_maxima") for r in forecasts)
    limits = _read(target, "field-limits")
    axes = {(r["study"], r["sensor"], r["axis"]) for r in forecasts if r["study"] != "adis"}
    assert {(r["study"], r["sensor"], r["axis"]) for r in limits} == axes
    assert all(int(r["original_rows"]) >= int(r["retained_vertices"]) > 0 for r in limits)
    projections = _read(target, "field-projections")
    keys = ("study", "sensor", "axis", "train_before_s", "tolerance_factor")
    feasible = {tuple(r[k] for k in keys) for r in limits if r["feasible"] == "True"}
    for role in ("least_walk", "most_walk"):
        actual = Counter(
            (tuple(r[k] for k in keys), int(r["requested_h"])) for r in projections if r["role"] == role
        )
        assert actual == Counter((case, hour) for case in feasible for hour in (2, 4, 8, 12, 24))
    ####
    assert all(r["uses_later"] == "True" and not r["physical_run_limit_s"] for r in projections)
####


def test_stationary_counterexample_keeps_the_original_short_time_drive(target: Path) -> None:
    projections = _read(target, "field-projections")
    by_role = {
        r["role"]: r for r in projections
        if r["study"] == "cpt7" and r["sensor"] == "gyro" and r["axis"] == "Z"
        and float(r["train_before_s"]) == 100 and float(r["tolerance_factor"]) == 1.2
        and int(r["requested_h"]) == 24
    }
    assert set(by_role) == {"least_walk", "most_walk", "stationary_instead"}
    assert all(float(r["source_max_factor_limit"]) <= 1.2 + 1e-10 for r in by_role.values())
    walk, stationary = by_role["most_walk"], by_role["stationary_instead"]
    assert float(stationary["q_si"]) == 0 and float(walk["stationary_std_si"]) == 0
    assert float(stationary["stationary_std_si"]) == pytest.approx(float(walk["q_si"]) * 60)
    assert float(walk["integral_sigma"]) > float(stationary["integral_sigma"]) > 0
####


def test_field_simulation_matches_exact_moments(target: Path) -> None:
    projections = _read(target, "field-projections")
    assert projections
    for projection in projections:
        assert not projection["physical_run_limit_s"]
        # Each path supplies one integral. Overlapping differences do not increase this bound.
        limit = 6 * sqrt(2 / int(projection["runs"]))
        for simulated, analytical in (("simulation_integral_rms", "integral_sigma"),
                                       ("simulation_allan_rms", "allan_deviation")):
            assert abs((float(projection[simulated]) / float(projection[analytical]))**2 - 1) < limit
        ####
    ####
####


def test_field_summary_counts_each_shared_trace_once(target: Path) -> None:
    forecasts = _read(target, "field-forecasts")
    field_summary = _read(target, "field-summary")
    for group in field_summary:
        # Two CPT7 grades share a measurement. Count each physical trace once.
        series = {
            (row["source_sha256"], row["sensor"], row["axis"]): row for row in forecasts
            if row["study"] != "adis" and all(row[k] == group[k] for k in ("method", "train_before_s", "terms"))
        }
        assert int(group["axes"]) == len(series) > 0
        for direction in ("under_2x", "over_2x"):
            assert int(group[direction + "_axes"]) == sum(int(r[direction]) > 0 for r in series.values())
        ####
    ####
    assert any(x["uses_same_study"] == "True" for x in _read(target, "field-points"))
####


def test_all_eligible_late_readings_are_paired_once(target: Path) -> None:
    data = json.loads((target / "predictions.json").read_text(encoding="utf-8"))
    report = _read(target, "review")
    assert Counter((r["device"], r["sensor"]) for r in report) == Counter(
        (device, sensor) for device in catalog if catalog[device].identity.kind == DeviceKind.HARDWARE
        for sensor in ("gyro", "accel")
    )
    assert not any(x["physical_run_limit_s"] for x in report)
    paired = _read(target, "pair-checks")
    direct = [r for r in paired if r["pair"] == "catalog"]
    late_points = {
        (key, point["t"]) for key, trace in data["traces"].items() for point in trace["points"] if point["t"] >= 7200
    }
    assert late_points and len(direct) == len(late_points)
    assert {(r["key"], float(r["tau_s"])) for r in direct} == late_points
    counts = Counter((r["device"], r["sensor"]) for r in direct)
    assert all(int(r["selected_count"] or 0) == counts[r["device"], r["sensor"]] for r in report)
    for direction, field in (("both low", "paired_both_low"), ("both high", "paired_both_high")):
        assert sum(r["direction"] == direction for r in direct) == sum(int(r[field] or 0) for r in report)
    ####
####


def test_paired_directions_use_the_full_source_band(target: Path) -> None:
    paired = _read(target, "pair-checks")
    assert any(r["pair"] == "early_flicker" for r in paired)
    for r in paired:
        a, b = float(r["first_si"]), float(r["second_si"])
        assert (r["direction"] == "both low") == (max(a, b) < float(r["lower_si"]))
        assert (r["direction"] == "both high") == (min(a, b) > float(r["upper_si"]))
        expected = max(1., float(r["lower_si"]) / max(a, b), min(a, b) / float(r["upper_si"]))
        assert float(r["gap_factor"]) == pytest.approx(expected, rel=1e-12)
        assert (r["outside_tolerance"] == "True") == (expected > 10**LOG_TOLERANCE)
    ####
####


def test_unobserved_channels_keep_empty_counts_and_checked_config_hashes(target: Path) -> None:
    data = json.loads((target / "predictions.json").read_text(encoding="utf-8"))
    report = _read(target, "review")
    assert all(not x["selected_under_2x"] and not x["extended_over_2x"] for x in report if not x["selected_count"])
    for row in report:
        axes = [row["selected_axes"]] if row["selected_axes"] == "unspecified" else list(row["selected_axes"])
        for axis in axes:
            method = data["traces"][f"{row['device']}/{row['sensor']}/{axis}"]["methods"]
            assert row["configuration_sha256"] == method["review_configured"]["config_sha256"]
            assert row["extended_sha256"] == method["review_extended"]["config_sha256"]
        ####
    ####
####


def test_late_summary_matches_original_readings_and_directional_totals(target: Path) -> None:
    report = _read(target, "review")
    direct = [r for r in _read(target, "pair-checks") if r["pair"] == "catalog"]
    assert direct
    total = {(x["method"], x["band"]): x for x in _read(target, "summary") if x["sensor"] == "both"}
    for role, tag in (("configured", "selected"), ("extended", "extended")):
        name = "review_" + role
        late = total[name, "7200_to_86400"]
        assert late["retrospective"] == "True" and int(late["source_blocks"]) == len({r["block"] for r in direct})
        assert (
            sum(int(total[name, k]["observations"]) for k in ("2h_to_4h", "4h_to_8h", "8h_to_12h", "12h_to_24h"))
            == int(late["observations"])
            == len(direct)
        )
        for field in ("under_2x", "over_2x", "under_1_5x", "over_1_5x"):
            assert int(late[field + "_count"]) == sum(int(x[tag + "_" + field] or 0) for x in report)
        ####
    ####
    for role, field in (("configured", "first_si"), ("extended", "second_si")):
        metric = total["review_" + role, "7200_to_86400"]
        assert int(metric["under_2x_count"]) == sum(float(x[field])*2 < float(x["lower_si"]) for x in direct)
        assert int(metric["over_2x_count"]) == sum(float(x[field]) > float(x["upper_si"])*2 for x in direct)
    ####
    trial = total["prefix_1000_FR", "7200_to_86400"]
    assert trial["retrospective"] == "False" and int(trial["under_2x_count"]) > 0 and int(trial["over_2x_count"]) > 0
####


def test_bmi088_walk_conflict_is_preserved_in_the_export(target: Path) -> None:
        assert all(x["technology"] and x["packaging"] != "unclassified" for x in _read(target, "transfer"))
        walk = {
            x["region"]: x
            for x in _read(target, "walk-ranges")
            if x["key"] == "bmi088/accel/Z" and x["rule"] == "possible" and x["role"] != "configured"
        }
        assert walk["all"]["feasible"] == "False"
        assert float(walk["beyond_tenth"]["required_min_si"]) > float(walk["through_tenth"]["allowed_max_si"])
####
