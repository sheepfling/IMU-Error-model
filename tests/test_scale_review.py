"""Cross-check individual evidence against configurations without requiring cached simulations."""

from collections import Counter
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from typing import Literal
from zipfile import ZipFile

import numpy as np
import pytest

from examples.catalog_explorer import figure_review
from examples.qualification.horizon import TIMES
from imu_catalog import catalog
from imu_catalog.qualification import (
    AxisTrace,
    figure_comparison,
    horizon_evidence,
    load_ledger,
    profile_scope,
    repeated_studies,
    operating_conditions,
    resolve_for_horizon,
)
from research.allan.package_review import archive, check_references, check_rows, source_files
from research.allan.validation.inputs import reconcile


def test_input_reconciliation_and_scope():
    counts = Counter()
    for row in catalog.offerings():
        seed = 117 if row.requires_seed else None
        use = profile_scope(row.device, row.profile, seed=seed)
        loaded = catalog[row.device].resolve(row.profile, seed=seed)
        assert use.purpose and use.restriction and use.sample_period_s == loaded.sample_period_s
        for sensor in ("gyro", "accel"):
            label, n, k = reconcile(row, sensor, use, loaded)
            assert label
            counts["source" if n is not None else "no coefficient"] += 1
            assert (k is not None) == ("walk" in getattr(use, sensor).terms)
        ####
    ####
    assert counts == {"source": 256, "no coefficient": 68}
    assert profile_scope("hg1930ba50", "standard").walk_statistic == "maximum"
    assert profile_scope("hg4930aa51", "ten_year").condition == "ten_year"
    assert profile_scope("hg1700ag59").gyro.correlation_s == 300
    assert profile_scope("hg1700ag59", "random_walk").gyro.terms == ("white",)
    assert profile_scope("ADIS16470").gyro.flicker_band_s == (1, 1000)
    assert profile_scope("livox_mid_360").noise_input == "component_proxy"
    assert profile_scope("livox_mid_360", "m3dgr_experimental").noise_input == "assembly_fit"
    assert (
        profile_scope("cat_3338538", "stochastic", seed=1).gyro.density_si
        != profile_scope("cat_3338538", "stochastic", seed=2).gyro.density_si
    )
    assert not profile_scope("ideal").accel.terms
####


def test_comparison_is_local_without_interpolation():
    axis = AxisTrace((1.0, 2.0, 20.0, 40.0, 80.0, 160.0), (1.0, 1.0, 1.0, 1.0, 2.0, 0.5), (1.0,) * 6)
    assert axis.matching_brackets() == [(1.0, 2.0), (20.0, 40.0)]
    assert axis.at(2.0).times_s == (2.0,)
    assert axis.at(3.0).status == "gap" and not axis.at(3.0).observed_over_model
    assert axis.at(60.0).observed_over_model == (1.0, 2.0)
    assert axis.at(60.0).status == "underpredicts"
    assert axis.at(150.0).status == "mixed"
    assert axis.at(160.0).status == "overpredicts"
    assert axis.at(161.0).status == "outside"
    assert AxisTrace((1.0,), (1.4,), (1.0,), 0.03).at(1.0).status == "borderline"
    assert AxisTrace((1.0,), (1.0,), ()).at(1.0).status == "incomparable"
    for bad in (0.0, -1.0, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            axis.at(bad)
        ####
    ####
####


def test_partial_and_provisional_sources_cannot_qualify_other_axes():
    (poster,) = repeated_studies("bmi088")
    assert poster.axis == "X" and poster.sensor == "accel" and poster.record_s is None
    a = poster.traces["X"]
    assert a.tau_s[0] >= catalog["bmi088"].resolve().sample_period_s
    assert a.at(60).status == "close" and a.at(43200).status == "underpredicts"
    assert a.at(86400).status == "outside"
    assert figure_comparison("ouster_os1_rev_c", sensor="gyro") is None
    assert figure_comparison("livox_avia", sensor="accel") is None
    result = resolve_for_horizon("bmi088", averaging_s=43200, mode="research")
    assert result.comparisons["accel"]["X"].status == "outside"
    assert result.independent[0].available == 1 and result.independent[0].axis == "X"
    assert horizon_evidence("bmi088").source_record_s == 43200
    legacy = figure_comparison("sbg_pulse_40", sensor="gyro")
    assert legacy and legacy.provisional and set(legacy.axes) == {"unspecified"}
    assert legacy.at(1)["unspecified"].status == "close"
    old = figure_comparison("iphone_4", sensor="accel")
    assert old and old.provisional and set(old.axes) == set("XYZ")
    assert all(x.status == "close" for x in old.at(1).values())
    assert all(x.status == "underpredicts" for x in old.at(7200).values())
    for key in ("nominal", "bias_walk"):
        study = figure_comparison("iphone_xr", key, sensor="accel")
        assert study and study.provisional and set(study.axes) == {"Y"}
        reading = study.at(300)["Y"]
        assert reading.status == ("underpredicts" if key == "nominal" else "borderline")
        assert study.at(7200)["Y"].status == "outside"
    ####
####


def test_frozen_pulse_fit_at_new_readings_and_legacy_gaps():
    key = "sbg_pulse_80"
    fit = figure_comparison(key, "long-fit-v1", sensor="gyro")
    assert fit and len(fit.supplemental_s) == 5
    assert fit.shared_devices == (key, key + "_oem")
    for t in fit.supplemental_s:
        assert 60 < t < 410
        for m in fit.at(t).values():
            assert m.times_s == (t,) and m.status == "close"
            assert 0.87 < m.observed_over_model[0] < 1.05
        ####
    ####
    assert not resolve_for_horizon(key, "long-fit-v1", averaging_s=300, sensor="gyro", mode="strict").issues
    for sensor in ("gyro", "accel"):
        result = resolve_for_horizon("sbg_pulse_40_v2", averaging_s=1, sensor=sensor, mode="research")
        points = result.comparisons[sensor]
        assert points["X"].status == "gap"
        assert all(points[a].observed_over_model for a in "YZ")
    ####
####


def test_browser_receives_only_printed_axes_and_actual_measurements():
    totals = Counter()
    for row in catalog.offerings():
        data = figure_review(row)
        for key, entry in data.items():
            source = figure_comparison(row.device, row.profile, sensor="gyro" if key == "gyro" else "accel")
            assert source and set(entry["traces"]) == set(source.axes)
            assert set(entry["cases"]) == set(map(str, TIMES))
            expected_status = "underpredicts" if row.device == "icm_20948" else "outside"
            assert all(c.status == expected_status for c in source.at(86400).values())
            for label, trace in source.axes.items():
                printed = entry["traces"][label]
                assert trace.tau_s == printed["tau_s"]
                y = np.degrees(trace.observed_si) if key == "gyro" else trace.observed_si
                np.testing.assert_allclose(printed["deviation"], y, rtol=1e-14)
                np.testing.assert_allclose(printed["variance"], np.square(y), rtol=1e-14)
            ####
            totals[key] += 1
        ####
    ####
    assert totals == {"gyro": 55, "accel": 55}
####


def test_named_panels_narrow_the_source_only_fit():
    screen = horizon_evidence("ADIS16470", "long-fit-v1")
    assert screen.primary_fit_intervals_s["gyro"][0][1] > 1800
    assert screen.screened_intervals_s["gyro"] == []
    assert screen.screened_intervals_s["accel"] == screen.primary_fit_intervals_s["accel"]
    research = resolve_for_horizon("ADIS16470", "long-fit-v1", sensor="gyro", averaging_s=1800, mode="research")
    assert "Independent runs" in " ".join(research.issues)
    table = {q.group: q for q in research.independent}
    assert table["runs_X"].total == 20 and table["runs_Y"].available < 20
    panels = table["devices_X"]
    assert panels.available == 12 and panels.close == 0 and panels.model_low == 12
    assert panels.observed_over_model and 1.45 < panels.observed_over_model[0] < 1.6
    with pytest.raises(ValueError, match="Independent runs"):
        resolve_for_horizon("ADIS16470", "long-fit-v1", sensor="gyro", averaging_s=1800, mode="strict")
    ####
    assert not resolve_for_horizon("ADIS16470", "long-fit-v1", sensor="accel", averaging_s=1800, mode="strict").issues
    for study in repeated_studies("ADIS16470"):
        assert study.printed_statistic == "variance"
        for line in study.traces.values():
            np.testing.assert_allclose(np.degrees(line.observed_si) ** 2, line.printed_values, rtol=1e-14)
        ####
        assert study.at(7200).available == 0
    ####
####


def test_independent_record_limits_and_filter_mismatch():
    source = figure_comparison("icm_20948", sensor="gyro")
    assert source and len(source.axes["X"].tau_s) == 95
    assert horizon_evidence("icm_20948").source_record_s == 66 * 3600
    assert "100 Hz" in source.condition
    assert not horizon_evidence("icm_20948").screened_intervals_s
    for a, trace in source.axes.items():
        # Cross-check the plotted minima against the study's rounded axis range (Table B.2).
        assert 13 <= min(trace.printed_values) <= 16
        day = trace.at(86400)
        assert day.times_s[0] < 86400 < day.times_s[1]
        assert day.status == "underpredicts" and len(day.source_bounds_over_model) == 2
        assert all(
            1 < lo < ratio < hi
            for (lo, hi), ratio in zip(day.source_bounds_over_model, day.observed_over_model, strict=True)
        )
        assert min(hi / lo for lo, hi in day.source_bounds_over_model) > 14
        assert trace.at(1).status == "overpredicts"
    ####
    accel = figure_comparison("icm_20948", sensor="accel")
    assert accel and all(94.5 <= min(t.observed_si) * 1e6 / 9.81 <= 98.5 for t in accel.axes.values())
    with pytest.raises(ValueError, match="Source interval"):
        AxisTrace((1.0,), (1.0,), (1.0,), source_interval_si=((1.1, 1.2),))
    ####
    for study in repeated_studies("icm_20948"):
        assert study.sample_hz == 1800 and study.axis == "unspecified"
        assert study.at(7200).available == 0
        assert all(t.tau_s[0] >= 0.005 for t in study.traces.values())
    ####
    for key in ("nominal", "band_density"):
        array = repeated_studies("ICM-42688-P", key)
        assert sum(q.at(1800).available for q in array) == 8
        assert all(q.sensor == "gyro" and q.axis == "unspecified" for q in array)
        assert not figure_comparison("ICM-42688-P", key, sensor="gyro")
    ####
####


def test_bmi_board_variance_is_converted_only_once():
    for sensor in ("accel", "gyro"):
        figure = figure_comparison("bmi088", sensor=sensor)
        assert figure and "100 Hz" in figure.condition
        for line in figure.axes.values():
            assert line.printed_statistic == "variance"
            values = np.degrees(line.observed_si) if sensor == "gyro" else np.asarray(line.observed_si)
            np.testing.assert_allclose(values**2, line.printed_values, rtol=1e-14)
            assert line.tau_s[0] == 0.01 and 20000 < line.tau_s[-1] < 21600
            assert line.at(7200).status == "underpredicts"
        ####
    ####
    assert not repeated_studies("livox_avia") and not repeated_studies("ouster_os1_rev_c")
####


def test_operating_conditions_do_not_transfer_to_other_hardware_or_observables():
    for item in catalog.offerings():
        if item.profile == "nominal" and item.device.startswith("hg"):
            assert operating_conditions(item.device)
        ####
    ####
    assert not operating_conditions("cat_3338538")
    gs520 = operating_conditions("trimble_gs520")
    assert {c.seconds for c in gs520 if c.kind == "warmup"} == {240, 600}
    assert {c.sensor for c in gs520 if c.kind == "resolution"} == {"gyro", "accel"}
    assert all(c.seconds is None for c in gs520 if c.kind != "warmup")
    (output,) = [c for c in gs520 if c.kind == "output"]
    assert output.page == 4 and "100 Hz" in output.text
    assert output not in operating_conditions("trimble_gs510")
    limits = [c for c in operating_conditions("hg4930aa51") if c.kind == "range"]
    assert limits[0].full_performance_dps == (375, 325, 325)
    assert not any(c.kind == "bias_window" for c in operating_conditions("hg4930an01"))
    for name in ("hg1120aa50", "hg4930aa51"):
        for t, fail in [(3599, False), (3600, True), (86400, True)]:
            result = resolve_for_horizon(name, duration_s=t, mode="research", sensor="gyro")
            assert any("stability condition" in issue for issue in result.issues) == fail
        ####
        result = resolve_for_horizon(name, averaging_s=3600, mode="research")
        assert not any("stability condition" in issue for issue in result.issues)
    ####
    assert not any(
        "stability condition" in msg
        for msg in resolve_for_horizon("hg4930aa51", mode="research", duration_s=3600, sensor="accel").issues
    )
####


def test_record_length_is_a_separate_constraint():
    record = horizon_evidence("icm_20948")
    assert record.whole_windows(86400) == 2 and record.physical_run_limit_s is None
    assert horizon_evidence("hg1930ca50").whole_windows(7200) is None
    for t in (0, -1, np.nan, np.inf):
        with pytest.raises(ValueError):
            record.whole_windows(t)
        ####
    ####
    result = resolve_for_horizon("xsens_mti_630", averaging_s=7200, mode="research")
    assert result.source_whole_windows == 1
    assert any("source record cannot supply" in s for s in result.issues)
    assert resolve_for_horizon("bmi088", duration_s=7200, mode="research").source_whole_windows is None
    assert horizon_evidence("iphone_13_pro").whole_windows(7200) == 4
    assert not horizon_evidence("iphone_13_pro").figure_ranges_s
####


def test_stationary_evidence_and_assumptions_stay_with_the_edition():
    for name in ("hg5700aa01", "hg5700ba01", "hg5700ca01"):
        assert "flicker" not in profile_scope(name).restriction
        assert "drift" in profile_scope(name).restriction
        assert "omits" in profile_scope(name, "random_walk").restriction
    ####
    regular = profile_scope("hg4930aa51").gyro.stability
    stabilization = profile_scope("hg4930as36").gyro.stability
    assert regular and "RMS" in regular.source
    assert stabilization and "RMS" not in stabilization.source
    assert "drift" in profile_scope("sbg_pulse_40").restriction
    assert "flicker" in profile_scope("ADIS16470", "band_density").restriction
    assert {c.page for c in operating_conditions("intel_realsense_l515")} == {13, 14}
    assert not any(c.kind == "startup" for c in operating_conditions("livox_avia"))
    assert all(c.kind == "identity" for c in operating_conditions("trimble_gs510"))
    for name in ("icm_40609_d", "iam_20680ht"):
        links = operating_conditions(name)
        assert len(links) == 2 and all(x.source_sha256 and len(x.location_pt) == 2 for x in links)
        item = resolve_for_horizon(name, duration_s=1, mode="research")
        assert not any("indexed text only" in x for x in item.limitations)
    ####
####


def test_two_hour_comparison_includes_each_profile_once():
    from research.allan.horizons import agreement, summary

    records = []
    for row in catalog.offerings():
        source = {s: figure_comparison(row.device, row.profile, sensor=s) for s in ("gyro", "accel")}
        records.extend(agreement(row.device, row.profile, source, horizon_evidence(row.device, row.profile)))
    ####
    assert len({(r["device"], r["profile"], r["averaging_s"]) for r in records}) == len(records)
    groups = {r["averaging_s"]: r for r in summary(records)}
    assert len(groups) == len(TIMES)
    assert groups[10]["central_close"] == 27 and groups[10]["close"] == 20
    assert groups[7200]["devices_compared"] == 19
    assert groups[7200]["both_sensors_low"] == 33 and groups[7200]["compared_xyz"] == 34
    assert groups[7200]["close"] == 1
    assert groups[14400]["edge"] == 4 and groups[14400]["compared"] == 16
    assert groups[86400]["compared"] == 1 and groups[86400]["physical_duration_supported"] == 0
    assert all(r["total"] == 162 and r["provisional"] == 6 and r["panels_only"] == 3 for r in groups.values())
####


def test_reported_coefficient_case_is_separate_from_the_baseline():
    from research.allan.models.adis16470_transfer import evaluate, finite_model, means, published_approximation
    from research.allan.models.growth import components

    tau = np.array([0.02, 1.0, 100.0, 5200.0])
    for method in range(3):
        axis = finite_model(method)
        whole = np.sqrt(sum(components(axis, tau).values()))
        for j, params in enumerate(means(method)):
            paper = published_approximation(params, tau)
            # Only the center of the finite flicker bank shares the source convention.
            assert whole[j, 2] == pytest.approx(paper[2], rel=1e-11, abs=0.0)
            assert whole[j, 1] != pytest.approx(paper[1], rel=1e-5, abs=0.0)
        ####
    ####
    rows = list(evaluate())
    other = [r for r in rows if r["study"] == "devices_X" and r["method"] == "CGMWM chi-square"]
    assert len(other) == 12 and sum(r["paper_under_by_more_than_reading_allowance"] for r in other) == 64
    assert not np.any(catalog["ADIS16470"].resolve().config.gyroscope.bias_random_walk_density)
####


def test_fits_never_learn_from_the_target():
    pytest.importorskip("scipy.optimize")
    from research.allan.models.forecast import predict
    from research.allan.models.transfer import calibrate, pairs, scores
    from research.allan.models.growth import components, solve

    pair = next(pairs())
    test = list(scores(pair, 100, "FR"))
    independent = [r for r in test if r["check"] == "other"]
    assert len(independent) == 12 and sum(r["all_later_points_close"] for r in independent) == 3
    assert all(r["train_last_s"] <= 100 < min(r["held_out_s"]) for r in test)
    a = next(iter(pair.training.traces.values()))
    samples = [(t, v) for t, v in zip(a.tau_s, a.observed_si, strict=True) if t <= 100]
    times, values = zip(*samples, strict=True)
    target = (200, 300)
    for model in ("F", "FR"):
        _, pred = predict(times, values, pair.density, target, model)
        fitted, _ = calibrate({"X": a}, pair.density, 100, model)
        np.testing.assert_allclose(pred, np.sqrt(sum(components(fitted, np.array(target)).values()))[0], rtol=1e-11)
    ####
    with pytest.raises(ValueError, match="overlaps"):
        predict(times, values, pair.density, (times[-1],), "FR")
    ####
    with pytest.raises(ValueError, match="second white"):
        solve(np.asarray(times), np.ones((1, len(times))), np.array([values]), np.ones(len(times), dtype=bool), "NFR")
    ####
####


def test_coordinates_can_remove_an_apparent_match():
    """Cross-check against moving the actual ordinate and the model abscissa."""
    from research.allan.models.growth import components

    checks: tuple[tuple[str, Literal["accel", "gyro"], str, float], ...] = (
        ("ADIS16500", "accel", "Y", 10000.0),
        ("ADIS16501", "gyro", "Z", 1000.0),
    )
    for device, sensor, axis, t in checks:
        fig = figure_comparison(device, "long-fit-v1", sensor=sensor)
        assert fig and fig.coordinate_check and "one-point" in fig.coordinate_check
        trace = fig.axes[axis]
        dx, dy = trace.edge_position_decades, trace.edge_height_decades
        assert trace.reading_allowance_decades == pytest.approx(dy + dx / 2)
        point = trace.at(t)
        assert point.status == "borderline" and abs(np.log10(point.observed_over_model[0])) < 0.15
        checked = resolve_for_horizon(device, "long-fit-v1", sensor=sensor, averaging_s=t, mode="research")
        assert any("sensitive to plot coordinates" in s for s in checked.issues)
        cfg = checked.profile.config.gyroscope if sensor == "gyro" else checked.profile.config.accelerometer
        times = t * 10.0 ** np.array([-dx, 0.0, dx])
        predictions = np.sqrt(sum(components(cfg, times).values()))["XYZ".index(axis)]
        assert np.max(abs(np.log10(predictions / predictions[1]))) <= dx / 2 + 1e-12
        observed = trace.observed_si[trace.tau_s.index(t)]
        assert np.max(abs(np.log10(observed / predictions))) + dy > 0.15
    ####
    pulse = figure_comparison("sbg_pulse_80", "long-fit-v1", sensor="gyro")
    assert pulse and pulse.coordinate_check and "2-pixel" in pulse.coordinate_check
    expected = 2 * (2 / (1325 - 427) + 1.5 / (1519 - 499))
    assert pulse.axes["X"].reading_allowance_decades == pytest.approx(expected)
    for point in pulse.at(7200).values():
        assert point.status == "close"
    ####
####


def test_honeywell_family_evidence_is_kept_separate():
    from examples.catalog.family_studies import family_data, related_coefficients
    from research.allan.capture.related import archive_rows

    studies = family_data()
    assert [(s["family"], s["record_hours"]) for s in studies] == [("hg1700", 2), ("hg1700", 8), ("hg1930", None)]
    points = list(archive_rows(studies))
    assert all(p["tested_suffix"] is None and p["averaging_s"] > 0 and p["adev_si"] > 0 for p in points)
    # Three distinct ordinate grids in B.24–26. Check the 1 s readings
    # against the recorded N coefficients in Yi, Table B.7, to within 5%.
    yi_gyro = studies[1]["figures"][0]
    for axis, expected in zip("XYZ", (6.93e-5, 5.17e-5, 8.64e-5), strict=True):
        trace = yi_gyro["series"][axis]
        assert all(a[0] < b[0] for a, b in zip(trace, trace[1:]))
        t, value = min(trace, key=lambda p: abs(p[0] - 1))
        assert value * np.sqrt(t) == pytest.approx(expected, rel=0.05)
    ####
    assert yi_gyro["axes"]["Y"] == {"figure": "B.25", "pdf_page": 173}
    first = next(p for p in points if p["figure"] == "3.156" and p["axis"] == "Z")
    assert first["averaging_s"] == pytest.approx(1, abs=0.02)
    assert np.degrees(first["adev_si"]) * np.sqrt(first["averaging_s"]) * 60 == pytest.approx(0.0615, abs=0.0001)
    assert all(c["tested_suffix"] is None and c["axis"] is None for c in related_coefficients())
    assert [c["equivalent_walk"] for c in related_coefficients()] == pytest.approx([0.03469, 0.0325776], abs=1e-5)
    for row in catalog.offerings():
        if catalog[row.device].identity.family in ("hg1700", "hg1930", "hg4930"):
            evidence = horizon_evidence(row.device, row.profile)
            assert not evidence.figure_ranges_s and evidence.source_record_s is None
            assert not evidence.screened_intervals_s and evidence.physical_run_limit_s is None
            assert figure_comparison(row.device, row.profile, sensor="gyro") is None
            assert figure_comparison(row.device, row.profile, sensor="accel") is None
        ####
    ####
####


def test_review_guides_have_local_targets_without_generated_results() -> None:
    """Resolve the actual reading guides against the offline source manifest alone."""
    root = Path(__file__).resolve().parents[1]
    paths = list(source_files(load_ledger()))
    assert paths and len(paths) == len(set(paths))
    with ZipFile(BytesIO(), "w") as snapshot:
        for path in paths:
            source = root / path
            assert source.is_file() and not source.is_symlink()
            # The link checker needs the guide text and only the names of its targets.
            snapshot.writestr(path.as_posix(), source.read_bytes() if path.suffix == ".md" else b"")
        ####
        check_references(snapshot)
    ####
####


def test_review_archive_only_includes_declared_data(tmp_path, monkeypatch):

    monkeypatch.chdir(tmp_path)
    report = Path("example.csv")
    report.write_text("device,profile\nA,base\nA,base\n", encoding="utf-8")
    keys = [("A", "base"), ("B", "test")]
    with pytest.raises(ValueError, match="repeated"):
        check_rows(report, keys, "device", "profile")
    ####
    report.write_text("device,profile\nB,test\nA,base\n", encoding="utf-8")
    check_rows(report, keys, "device", "profile")
    with pytest.raises(ValueError, match="missing"):
        check_rows(report, [*keys, ("C", "test")], "device", "profile")
    ####
    target = tmp_path / "result.zip"
    guide = "[Report](example.csv)"
    archive(target, [report], readme=guide)
    original = target.read_bytes()
    with ZipFile(target) as snapshot:
        assert snapshot.namelist() == ["README.md", "example.csv", "SHA256SUMS"]
        for line in snapshot.read("SHA256SUMS").decode().splitlines():
            digest, item = line.split("  ")
            assert digest == sha256(snapshot.read(item)).hexdigest()
        ####
    ####
    archive(target, [report], readme=guide)
    assert target.read_bytes() == original
    with pytest.raises(ValueError, match="Repeated review file"):
        archive(target, [report, report], readme=guide)
    ####
    notes = Path("notes/review.md")
    notes.parent.mkdir()
    notes.write_text("[Data](../example.csv#x) [Study](https://example.org/source.pdf)", encoding="utf-8")
    archive(tmp_path / "notes.zip", [report, notes], readme="[Notes](notes/review.md)")
    with pytest.raises(ValueError, match="Missing review link from notes/review.md to example.csv"):
        archive(target, [notes], readme="[Notes](notes/review.md)")
    ####
    assert target.read_bytes() == original
    for item in (Path("source.pdf"), Path("../private.json"), Path("image.png"), Path("extra.yaml")):
        with pytest.raises(ValueError, match="Unexpected report input"):
            archive(target, [report, item])
        ####
        assert target.read_bytes() == original
    ####
####

def test_original_cells_agree_with_each_selected_input():
    import json

    from research.allan.capture.cells import FILE, checks, records

    register = json.loads(FILE.read_bytes())
    data = list(checks(register))
    assert Counter(row["quantity"] for row in data) == {
        "White input": 324, "Bias diffusion": 10, "Reported stability": 191
    }
    assert Counter(r["status"] for r in data if r["quantity"] == "White input" and r["sensor"] == "gyro") == {
        "PDF": 113, "PDF outlines": 1, "Product table": 12, "Author file": 2, "No external coefficient": 34
    }
    for r in data:
        if r["status"] == "No external coefficient":
            assert r["source_xyz_si"] is None and r["source_device"] is None
        else:
            assert r["url"] and len(r["source_xyz_si"]) == 3
        ####
    ####
    # The final superscript on the second number is a footnote.
    row = records(register)["hg1930ba50", "standard"]
    assert [cell[0] for cell in row["arw"][1:]] == ["0.125", "0.09", "0.09"]
    row["arw"][2][0] = "0.095"
    with pytest.raises(ValueError, match="Different readings.*hg1930ba50"):
        list(checks(register))
    ####
    row["arw"][2][0] = "0.09"
    row["vrw"][0] = "m/s/√h"
    with pytest.raises(AssertionError, match="hg1930ba50.*vrw"):
        list(checks(register))
    ####
####


def test_public_input_evidence_keeps_specific_cells_and_donors():
    hg = profile_scope("hg5700ca01").source_inputs
    assert hg and hg.access == "PDF" and "RMS" in hg.condition
    assert hg.cells[0].printed == "0.006" and hg.cells[0].page == 1 and len(hg.cells[0].location_pt) == 4
    band = profile_scope("ADIS16507-3", "band_density").source_inputs
    assert band and [(a.axes, a.printed) for a in band.cells if a.field == "gyro_density"] == [("XY","6.1"),("Z","7.0")]
    assert not any(c.field == "arw" for c in band.cells)
    donor = profile_scope("livox_avia").source_inputs
    assert donor and donor.source_device == "bmi088" and donor.component_proxy
    assembly = profile_scope("livox_avia", "m3dgr_experimental").source_inputs
    assert assembly and assembly.source_device == "livox_avia" and not assembly.component_proxy
    assert len(assembly.cells) == 12 and all(c.line and not c.page for c in assembly.cells)
    assert profile_scope("cat_3338538").source_inputs is None
    for part in ("iam_20680ht", "ouster_os0_rev_7_1", "ouster_os1_rev_7_1"):
        tdk = profile_scope(part).source_inputs
        assert tdk and tdk.sha256 and tdk.access == "PDF"
        assert tdk.component_proxy == (part != "iam_20680ht")
        assert [(cell.page, cell.printed) for cell in tdk.cells] == [(9, "0.005"), (10, "135")]
        assert all(len(cell.location_pt) == 4 for cell in tdk.cells)
    ####
####


def test_typical_allan_minimum_applies_only_when_defined_by_the_source():
    from research.allan.capture.cells import minimum_checks

    cases = list(minimum_checks())
    assert len(cases) == 30
    assert all(r["sensor"] == "gyro" and r["model_at_same_time"] < r["lowest_reading"] for r in cases)
    assert {r["figure"] for r in cases} == {"Analog Devices Rev. 0, p. 11, Fig. 7", "Analog Devices Rev. 0, p. 11, Fig. 8"}
    for name in ("ADIS16575-2", "ADIS16576-3", "ADIS16577-2"):
        limit = 36.0 if name.endswith("-2") else 7.84
        assert profile_scope(name).gyro.white_below_minimum_s() == pytest.approx((limit,)*3)
        assert profile_scope(name).accel.white_below_minimum_s() is None
        for t in (limit-1,limit,limit+1):
            decision = resolve_for_horizon(name, averaging_s=t, mode="research")
            assert any("typical Allan minimum" in s for s in decision.issues) == (t>limit)
            assert decision.issues
        ####
        run = resolve_for_horizon(name, duration_s=7200, mode="research")
        assert not any("typical Allan minimum" in s for s in run.issues)
    ####
    assert profile_scope("hg1930ca50").gyro.white_below_minimum_s() is None
    assert profile_scope("ADIS16470", "random_walk").gyro.white_below_minimum_s() is None
####


def test_additive_obstructions_require_favorable_endpoint_errors() -> None:
    t = (1., 100.)
    for values in ((1., 10.), (10., 1.)):
        fit = AxisTrace(t, values, ()).additive_limits()
        assert fit.conflict is None and fit.white_error_decades is None
        assert not fit.shape_error_decades
    ####
    for values in ((1., 100.), (100., 1.)):
        bounds = AxisTrace(t, values, (), .05).additive_limits()
        assert bounds.conflict == "additive_shape" and bounds.shape_pair_s == t
        assert bounds.shape_error_decades == pytest.approx(.45)
    ####
    # With two permissive source intervals, 2 -> 20 is consistent with slope 1/2.
    loose = AxisTrace(t, (1., 100.), (), source_interval_si=((.5, 2.), (20., 120.)))
    assert loose.additive_limits().conflict is None
    floor = loose.additive_limits(4.)
    assert floor.conflict == "fixed_white" and floor.white_time_s == 1.
    assert floor.white_error_decades == pytest.approx(np.log10(2.))
    for n in (-1., float("inf"), float("nan")):
        with pytest.raises(ValueError):
            loose.additive_limits(n)
        ####
    ####
####


def test_additive_bound_matches_exhaustive_search_and_preserves_source_axes() -> None:
    # Same lower bound for a sparse trace with an arbitrary time gap.
    rng = np.random.default_rng(4105)
    x = np.sort(rng.uniform(-2., 4., size=113))
    y = rng.normal(size=len(x))
    result = AxisTrace(tuple(10. ** x), tuple(10. ** y), (), .015).additive_limits()
    brute = max((abs(y[i]-y[j])-.5*(x[i]-x[j]))/2 for i in range(len(x)) for j in range(i))
    assert result.shape_error_decades == pytest.approx(brute-.015)
    for name in ("sbg_pulse_80", "sbg_pulse_80_oem"):
        panel = figure_comparison(name, sensor="gyro")
        assert panel and panel.axes["X"].additive_limits().conflict is None
        for key in ("Y", "Z"):
            obstruction = panel.axes[key].additive_limits()
            assert obstruction.conflict == "additive_shape"
            assert obstruction.shape_pair_s == pytest.approx((.13200435, 23.47406135))
            assert .42 < obstruction.shape_error_decades < .44
        ####
    ####
    split = profile_scope("hg1930ca50", "standard").gyro
    assert split.white_input_si("unspecified") is None
    assert split.white_input_si("Y") != split.white_input_si("X")
    other = figure_comparison("bmi088", sensor="gyro")
    assert other
    for axis, trace in other.axes.items():
        limit = trace.additive_limits(profile_scope("bmi088").gyro.white_input_si(axis))
        assert limit.conflict == "fixed_white"
    ####
####


def test_case_comparison_has_no_points_beyond_scope_or_across_gaps() -> None:
    from examples.catalog.cases import change, restrict
    from research.allan.validation.paired import error_bounds

    times = (1., 2., 5., 10.)
    trace = AxisTrace(times, (1., 2., 3., 4.), (2., 2., 2., 1.), .01)
    assert restrict(trace, 6., (1., 7.)).status == "case_limit"
    assert not restrict(trace, 6., (1., 7.)).observed_over_model
    check = change(trace, trace, 10., (1., 10.))
    assert check["observed_direction"] == "up"
    assert check["observed_change_decades"] == pytest.approx(np.log10(4.))
    assert check["configured_change_decades"] == pytest.approx(np.log10(.5))
    assert change(trace, trace, 10., (2., 10.))["observed_direction"] is None
    gap = AxisTrace((1., 10.), (1., 4.), (2., 1.))
    assert change(gap, gap, 10., None)["observed_direction"] is None
    band = AxisTrace(times, (1., 2., 3., 4.), (2., 2., 2., 1.), .01,
                     source_interval_si=((.5, 2.), (1., 3.), (2., 4.), (1., 5.)))
    assert change(band, band, 10., None)["observed_direction"] == "unresolved"
    assert error_bounds(band, band.at(10.)) == pytest.approx((0., np.log10(5.)+.01))
    assert not error_bounds(band, band.at(11.))
####


def test_all_optional_cases_use_the_same_observations_and_preserve_failures() -> None:
    from examples.catalog.cases import prediction
    from research.allan.validation.paired import tables

    records = tables()
    checks, details = records["case_checks"], records["case_traces"]

    def key(r: dict) -> tuple:
        return r["device"], r["profile"], r["role"], r["averaging_s"]
    ####
    assert len({key(r)[:3] for r in checks}) == 114
    assert len({key(r) for r in checks}) == len(checks)
    matched = {key(r): r for r in checks if r["averaging_s"] == 7200 and r["peak_error"]}
    assert len(matched) == 19
    assert all(r["primary_coverage"] == "xyz" and r["peak_error"] == "smaller" for r in matched.values())
    assert all(r["configured_close"] is False for r in matched.values())
    assert sum(r["case_close"] for r in matched.values()) == 13
    assert {r["device"] for r in matched.values() if not r["case_close"]} == {
        "ADIS16500", "ADIS16501", "ADIS16507-2", "ADIS16507-3", "ADIS16577-2", "bmi088",
    }
    assert {r["device"] for r in matched.values() if len(r["long_fit_screened_sensors"] or []) == 2} == {
        "sbg_pulse_80", "sbg_pulse_80_oem",
    }
    for row in checks:
        if row["kind"] == "short":
            assert .1 <= row["averaging_s"] <= 1.
        elif row["kind"] == "window_fit":
            assert row["averaging_s"] <= 7200
            if row["averaging_s"] == 7200:
                assert row["primary_coverage"] == "case_limit" and row["case_close"] is None
            ####
        elif row["device"] == "hg5700ba01":
            assert row["primary_coverage"] == "no_primary" and row["case_close"] is None
        elif row["device"] == "icm_20948" and row["averaging_s"] == 10:
            assert row["peak_error"] == "larger"
            assert row["configured_close"] and not row["case_close"]
        ####
    ####
    rising = [r for r in details if key(r) in matched and r["panel"] == "primary" and r["observed_direction"] == "up"]
    assert len(rising) == 63
    assert all(r["configured_change_decades"] <= 0 for r in rising)
    assert sum(r["case_change_decades"] > 0 for r in rising) == 56
    site = {(r.device, r.profile): figure_review(r) for r in catalog.offerings()}
    published_rows = 0
    for row in details:
        if row["panel"] == "primary" and row["averaging_s"] in TIMES:
            figure = site[row["device"], row["profile"]][row["sensor"]]
            options = figure["traces"][row["axis"]]["alternatives"]
            reading = options[row["role"]].get(str(row["averaging_s"]))
            if reading:
                published_rows += 1
                assert reading["status"] == row["case_status"]
                assert reading["observed_over_model"] == row["observed_over_case"]
                trend = reading["trend"]
                if trend:
                    assert all(value == row[field] for field, value in trend.items())
                ####
            else:
                assert not row["paired"]
            ####
        ####
        if row["case_status"] == "case_limit":
            assert not row["paired"] and not row["observed_over_case"]
        ####
        if row["paired"]:
            assert len(row["points_s"]) == len(row["observed_over_case"]) == len(row["observed_over_configured"])
            assert len(row["points_s"]) in (1, 2)
        ####
    ####
    assert published_rows == 1378
    anisotropic = catalog["hg1930ca50"].resolve("standard").config
    assert not prediction(anisotropic, "gyro", "unspecified", (1.,))
####


def test_shared_fit_preserves_each_white_level_and_original_time_grid() -> None:
    pytest.importorskip("scipy.optimize")
    from research.allan.models.forecast import shared_fit
    from research.allan.models.growth import flicker

    samples = []
    for density, times in ((.05, (.05, .2, 5., 50., 500.)), (.3, (.04, .4, 10., 50., 350.)),
                           (.15, (.1, 8., 12., 20., 80., 360., 432.))):
        t = np.asarray(times)
        y = np.sqrt(density**2 / t + .025**2 * flicker(t) + .0012**2 * t / 3)
        samples.extend((u, v, density) for u, v in zip(times, y, strict=True))
    ####
    result = shared_fit(samples, 5623., "FR")
    assert result == pytest.approx(dict(F=.025, R=.0012), rel=1e-7)
    assert shared_fit(samples[::-1], 5623., "FR") == result
    with pytest.raises(ValueError, match="held-out"):
        shared_fit(samples, 500., "FR")
    ####
####


def test_shared_prediction_uses_exactly_the_per_axis_training_prefixes() -> None:
    pytest.importorskip("scipy.optimize")
    from research.allan.models.forecast import forecasts, pooled

    records = []
    for name in ("ADIS16500", "ADIS16501", "ADIS16507-2", "ADIS16507-3"):
        panel = figure_comparison(name, sensor="gyro")
        assert panel
        for axis, trace in panel.axes.items():
            n = profile_scope(name).gyro.white_input_si(axis)
            assert n
            for entry in forecasts(trace, n, 7200):
                records.append(dict(device=name, profile="nominal", sensor="gyro", axis=axis, provisional=False, **entry))
            ####
        ####
    ####
    assert not list(pooled([r for r in records if r["axis"] != "Y"]))
    grouped = list(pooled(records))
    assert len(grouped) == len(records) == 48
    for row in grouped:
        assert row["train_last_s"] <= 7200 / row["lag_factor"] < row["held_out_s"][0]
        if row["model"] == "FR" and row["axis"] == "Y":
            assert row["observed_over_forecast"][-1] > 1.6
            assert 1.02 < row["held_out_si"][-1] / row["per_axis_prediction_si"][-1] < 1.15
        ####
    ####
    with pytest.raises(ValueError, match="Duplicate axis"):
        list(pooled([*records, records[0]]))
    ####
####


def test_case_sources_count_shared_publications_and_retain_mixed_grades() -> None:
    from research.allan.validation.paired import source_groups, tables

    records = tables()
    checks, details, groups = records["case_checks"], records["case_traces"], records["case_sources"]
    assert groups == list(source_groups(checks[::-1], details[::-1]))
    assert {g["purpose"] for g in groups if g["averaging_s"] == 1} == {"short", "long"}
    assert Counter(
        (g["averaging_s"], m["device"], m["profile"], m["role"], m["configured_close"], m["case_close"])
        for g in groups for m in g["members"]
    ) == Counter(
        (r["averaging_s"], r["device"], r["profile"], r["role"], r["configured_close"], r["case_close"])
        for r in checks if r["primary_coverage"] in ("xyz", "reported_axes")
    )
    two_hours = [g for g in groups if g["averaging_s"] == 7200]
    assert Counter(g["outcome"] for g in two_hours) == {"all": 5, "mixed": 1, "none": 4}
    assert sum(g["cases"] for g in two_hours) == 19
    assert sum(g["case_close"] for g in two_hours) == 13
    pulse, = [g for g in two_hours if "sbg_pulse_80" in g["devices"]]
    assert pulse["gyro_sha256"] != pulse["accel_sha256"]
    assert pulse["devices"] == ["sbg_pulse_80", "sbg_pulse_80_oem"]
    mixed, = [g for g in two_hours if g["outcome"] == "mixed"]
    assert [r["device"] for r in mixed["members"] if r["case_close"]] == ["ADIS16507-1"]
    sample = next(t for t in details if t["panel"] == "primary" and t["paired"])
    with pytest.raises(ValueError, match="Ambiguous primary source"):
        list(source_groups(checks, [*details, dict(sample, source_sha256="0"*64)]))
    ####
####
