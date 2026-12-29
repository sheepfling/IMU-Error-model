"""Checks for optional long-run comparisons and their separation from hardware profiles."""

from collections import Counter
from io import StringIO
from math import hypot, radians, sqrt
from typing import Literal

import numpy as np
import pytest

from imu_error_model import load_profile_document_stream
from imu_catalog import catalog
from imu_error_model.processes import flicker_component_parameters
from imu_catalog.qualification import (
    RunScenario, figure_comparison, load_ledger, model_coverage, profile_scope, resolve_for_horizon, run_scenario,
    short_noise_case, stress_case,
)
from research.allan.models.component_transfer import screen


def test_run_scenarios_are_opt_in_and_serializable() -> None:
    counts: Counter[str] = Counter()
    for row in catalog.offerings():
        case = run_scenario(row.device, row.profile)
        if case is None:
            continue
        ####
        counts[case.kind] += 1
        assert case.physical_run_limit_s is None
        assert RunScenario.model_validate_json(case.model_dump_json()) == case
        loaded = load_profile_document_stream(StringIO(case.document.model_dump_json()))
        assert not loaded.metadata.active and "unqualified_run" in loaded.metadata.tags
        assert loaded.config.gyroscope == case.document.gyroscope
        assert loaded.config.accelerometer == case.document.accelerometer
        expected = [1, 60, 600, 3600, 7200, 14400, 28800, 43200, 86400]
        assert [round(e.seconds) for e in case.examples] == (expected[:5] if case.kind == "window_fit" else expected)
        with pytest.raises(ValueError, match="No physical run"):
            resolve_for_horizon(row.device, row.profile, duration_s=7200, mode="strict")
        ####
    ####
    assert {"family", "grade", "component", "reported", "experimental", "persistence", "axis_fit",
            "stress", "replay", "window_fit"} <= counts.keys()
    assert run_scenario("cat_3338538", "stochastic") is None
    assert run_scenario("iphone_xr", "bias_walk") is None
    with pytest.raises(ValueError, match="Unknown profile"):
        run_scenario("hg4930ca51", "invented")
    ####
####


def test_walk_preserves_white_input_and_matches_native_discrete_integral() -> None:
    for device, kind in (("hg4930ca51", "family"), ("hg4930aa51", "family")):
        selected = catalog[device].resolve()
        case = run_scenario(device)
        assert case and case.kind == kind
        dt = selected.sample_period_s
        assert dt == case.document.sample_period_s
        assert selected.config.gyroscope.bias_random_walk_density == 0
        for name, k in (("gyroscope", 1.0139e-7), ("accelerometer", 1.5946e-5)):
            axis = getattr(selected.config, name)
            assert getattr(case.document, name) == axis.model_copy(update={"bias_random_walk_density": k})
            for sample in case.examples:
                n = round(sample.seconds / dt)
                walk = k**2 * dt**3 * n * (n + 1) * (2 * n + 1) / 6
                sigma = sqrt(axis.white_noise_density**2 * sample.seconds + walk)
                values = sample.scenario_gyro_rad if name == "gyroscope" else sample.scenario_accel_m_s
                assert values == pytest.approx([sigma] * 3, rel=1e-9)
            ####
        ####
    ####
####


def test_ffi_proxy_preserves_grade_and_only_adds_flicker() -> None:
    selected = catalog["hg1930ca50"].resolve("standard")
    case = run_scenario("hg1930ca50", "standard")
    assert case and case.kind == "family"
    gyro = case.document.gyroscope
    cov = gyro.noise_covariance
    assert cov and cov == selected.config.gyroscope.noise_covariance
    assert cov[0][0] > cov[1][1] == cov[2][2]
    assert gyro.flicker_bias_std == pytest.approx(0.664 * radians(1) / 3600)
    assert gyro.bias_std == gyro.bias_random_walk_density == 0
    assert case.examples[0].scenario_gyro_rad[0] > case.examples[0].scenario_gyro_rad[1]
####


def test_persistent_bias_replaces_instead_of_duplicating_drift() -> None:
    case = run_scenario("hg5700ca01")
    assert case and case.kind == "persistence"
    base = catalog["hg5700ca01"].resolve().config.gyroscope
    frozen = case.document.gyroscope
    assert frozen.bias_correlation_time is None and frozen.bias_std == 0
    assert isinstance(base.turn_on_bias_std, float) and isinstance(base.bias_std, float)
    assert frozen.turn_on_bias_std == pytest.approx(hypot(base.turn_on_bias_std, base.bias_std))
    last = case.examples[-1]
    assert last.scenario_gyro_rad[0] > last.gyro_rad[0]
####


def test_stability_sensitivity_uses_grade_not_common_brand() -> None:
    for device, profile in (("hg1120ca50", "nominal"), ("hg1120ca50", "full_temperature"),
                            ("hg1125ba01", "nominal"), ("hg4930ca51", "ten_year"), ("hg4930as36", "nominal")):
        case = run_scenario(device, profile)
        scope = profile_scope(device, profile)
        assert case and case.kind == "grade" and not case.changes_white_input
        assert "Luong" not in case.source
        for cfg, ref, scale in ((case.document.gyroscope, scope.gyro.stability, radians(1) / 3600),
                                (case.document.accelerometer, scope.accel.stability, 9.80665e-6)):
            assert ref and cfg.bias_random_walk_density == 0
            _, std = flicker_component_parameters(cfg)
            assert np.linalg.norm(std) == pytest.approx(ref.xyz[0] * scale)
        ####
    ####
####


def test_reported_fits_are_existing_profiles_and_only_assemblies_replace_white() -> None:
    for d in ("iphone_xr", "iphone_13_pro", "livox_avia", "livox_mid_360"):
        case = run_scenario(d)
        assert case and case.kind == "reported" and case.basis_profile
        assert case.changes_white_input == d.startswith("livox")
        reported = catalog[d].resolve(case.basis_profile)
        assert reported.config.gyroscope == case.document.gyroscope
        assert reported.config.accelerometer == case.document.accelerometer
        assert run_scenario(d, case.basis_profile) is None
    ####
####


@pytest.mark.parametrize("sensor", ["gyro", "accel"])
def test_component_fit_requires_holdout_improvement_and_rising_axes(sensor: Literal["gyro", "accel"]) -> None:
    pytest.importorskip("scipy")
    accepted = screen("icm_20948", sensor)
    assert accepted.use_for_sensitivity
    # Observed late slopes exceed even the +1/2 slope of a pure random walk.
    assert min(accepted.observed_late_slopes.values()) > 0.5
    for split in ("alternate", "late"):
        combined = accepted.fits[split, "FR"].log10_rms
        assert all(combined < accepted.fits[split, other].log10_rms for other in ("W", "F", "R"))
    ####
    assert not screen("bmi088", sensor).use_for_sensitivity
    report = accepted.export()
    assert report["observed_late_slopes"] == accepted.observed_late_slopes
    report["fits"]["all"]["FR"]["amplitudes_si"].clear()
    assert set(accepted.fits["all", "FR"].amplitudes_si) == {"F", "R"}
####


def test_component_transfer_requires_an_identified_chip() -> None:
    for device in ("icm_20948", "ouster_os1_rev_c", "ouster_os1_rev_d"):
        case = run_scenario(device)
        assert case and case.kind == "component" and not case.changes_white_input
        for axis in (case.document.gyroscope, case.document.accelerometer):
            assert axis.bias_random_walk_density and axis.flicker_bias_std
        ####
    ####
    for d in ("ouster_os1_rev_7_1", "bmi088", "livox_horizon", "iphone_4"):
        assert run_scenario(d) is None
    ####
####


def test_short_fit_compares_deviation_and_uses_original_study_rate() -> None:
    for d in ("icm_20948", "bmi088"):
        case = short_noise_case(d)
        assert case and not case.document.metadata.active and case.physical_run_limit_s is None
        assert case.document.sample_period_s == 0.01
        assert catalog[d].resolve().sample_period_s == 0.005
        assert len(case.held_out_error_with_allowance) == 6
        assert max(case.held_out_error_with_allowance.values()) < 0.08
        source = figure_comparison(d, sensor="gyro")
        assert source and case.source_sha256 == source.source_sha256
        trace = source.axes["X"]
        t = np.array(trace.tau_s)
        values = np.array(trace.observed_si)
        mask = (t >= 0.1) & (t <= 1)
        covariance = case.document.gyroscope.noise_covariance
        assert covariance and covariance[0][0] == pytest.approx(np.exp(np.mean(np.log(t[mask] * values[mask]**2))))
        assert load_profile_document_stream(StringIO(case.document.model_dump_json())).config.gyroscope == case.document.gyroscope
    ####
    assert short_noise_case("ouster_os1_rev_c") is None
####


def test_axis_fit_replays_disjoint_grid_checks_without_reclassifying_the_baseline() -> None:
    from research.allan.models.axis_transfer import screens
    from research.allan.models.growth import components

    decisions = screens()
    assert set(decisions) == {row.device for row in load_ledger().reviews if row.decision == "withheld"}
    assert {n for n, d in decisions.items() if d.passes} == {"ADIS16577-2", "ADIS16577-3"}
    assert decisions["ADIS16577-2"].band_checks and decisions["sbg_pulse_20"].band_checks
    assert not decisions["ADIS16577-2"].band_checks["1000"].passes
    assert decisions["sbg_pulse_20"].band_checks["1000"].passes
    for device, decision in decisions.items():
        case = run_scenario(device)
        if decision.replay_passes:
            assert not decision.passes and case and case.kind == "replay"
            continue
        ####
        if not decision.passes:
            assert case is None or case.kind == "window_fit"
            continue
        ####
        assert decision.reading_sensitive and case and case.kind == "axis_fit"
        assert not case.changes_white_input
        for sensor, cfg in (("gyro", case.document.gyroscope), ("accel", case.document.accelerometer)):
            source = figure_comparison(device, sensor="gyro" if sensor == "gyro" else "accel")
            assert source
            for index, axis in enumerate("XYZ"):
                trace = source.axes[axis]
                record = decision.panels["gyro" if sensor == "gyro" else "accel"].axes[axis]
                assert set(record.train_s).isdisjoint(record.validation_s)
                assert set(record.train_s).isdisjoint(trace.supplemental_s)
                assert max(record.prefix_s) < min(record.tail_s)
                tau = np.array(record.validation_s)
                y = [trace.observed_si[trace.tau_s.index(t)] for t in tau]
                model = np.sqrt(sum(components(cfg, tau).values()))[index]
                error = np.mean(np.log10(model / y)**2)**0.5
                selected = record.models[record.model]
                assert set(selected.amplitudes_si) == set(record.model)
                assert error == pytest.approx(selected.alternating, rel=1e-7, abs=1e-12)
                assert error < 0.15
            ####
        ####
    ####
####


def test_machine_control_stress_preserves_initial_variance_and_native_innovations() -> None:
    from imu_error_model.processes import gauss_markov_parameters
    from research.allan.models.run_scenarios import INDUSTRIAL

    assert len(INDUSTRIAL) == 8
    for device in INDUSTRIAL:
        case = run_scenario(device)
        base = catalog[device].resolve()
        assert case and case.kind == "stress" and not case.changes_white_input
        assert run_scenario(device, "optimistic") is None
        assert run_scenario(device, "pessimistic") is None
        for channel in ("gyroscope", "accelerometer"):
            original = getattr(base.config, channel)
            changed = getattr(case.document, channel)
            dt = base.sample_period_s
            _, q = gauss_markov_parameters(original.bias_std, original.bias_correlation_time, dt)
            assert changed.bias_random_walk_density**2 * dt == pytest.approx(q, rel=1e-12, abs=0)
            assert changed.bias_std == 0 and changed.bias_correlation_time is None
            assert changed.turn_on_bias_std == pytest.approx(hypot(original.turn_on_bias_std, original.bias_std))
            assert changed.measurement_range == original.measurement_range
            assert changed.quantization_step == original.quantization_step
        ####
    ####
####


def test_short_figure_estimates_use_only_five_sampled_points_and_no_transferred_axes() -> None:
    for series in (16475, 16477):
        for grade in (1, 2, 3):
            name = f"ADIS{series}-{grade}"
            case = short_noise_case(name)
            assert case and case.document.sample_period_s == catalog[name].resolve().sample_period_s
            assert "manufacturer_figure" in case.document.metadata.tags
            assert not case.document.metadata.active
            alternative = run_scenario(name)
            assert alternative is None or alternative.changes_white_input
            for sensor, config in (("gyro", case.document.gyroscope), ("accel", case.document.accelerometer)):
                figure = figure_comparison(name, sensor="gyro" if sensor == "gyro" else "accel")
                assert figure and figure.title in case.source
                for i, axis in enumerate("XYZ"):
                    key = sensor + " " + axis
                    trace = figure.axes[axis]
                    t = case.readings_s[key]
                    assert len(t) == 5 and t[0] == 0.1 and t[-1] == 1
                    values = np.log10([trace.observed_si[trace.tau_s.index(x)] * sqrt(x) for x in t])
                    worst = max(abs(v - np.mean(np.delete(values, j))) for j, v in enumerate(values))
                    assert case.held_out_error_with_allowance[key] == pytest.approx(worst + trace.reading_allowance_decades)
                    assert worst + trace.reading_allowance_decades <= 0.15
                    assert config.noise_covariance
                    assert sqrt(config.noise_covariance[i][i]) == pytest.approx(10**np.mean(values))
                ####
            ####
        ####
    ####
####


def test_figure_reproduction_keeps_all_points_and_the_prediction_veto() -> None:
    import json
    from research.allan.models.growth import components
    from research.allan.models.run_scenarios import AXIS_FITS

    screens = json.loads(AXIS_FITS.read_bytes())
    assert {d for d, r in screens.items() if r.get("replay_passes")} == {
        "ADIS16505-1", "ADIS16505-2", "ADIS16505-3", "ADIS16507-1", "sbg_pulse_20",
    }
    for device, row in screens.items():
        if not row.get("replay_passes"):
            continue
        ####
        case = run_scenario(device)
        assert case and case.kind == "replay" and not row["passes"] and not case.changes_white_input
        for sensor, cfg in (("gyro", case.document.gyroscope), ("accel", case.document.accelerometer)):
            panel = row["panels"][sensor]
            fig = figure_comparison(device, sensor="gyro" if sensor == "gyro" else "accel")
            assert fig
            for i, axis in enumerate("XYZ"):
                trace = fig.axes[axis]
                fit = panel["axes"][axis]["replay"]
                model = np.sqrt(sum(components(cfg, np.array(trace.tau_s)).values()))[i]
                worst = max(abs(np.log10(model / trace.observed_si)))
                assert worst == pytest.approx(fit["models"][fit["model"]]["checks"]["both"]["max_error"])
                assert worst <= fit["max_error"] + 1e-10 and fit["max_error"] <= 0.15
                for check in panel["simulation"]["estimates"]:
                    # 512 paths with multiple adjacent blocks. Catch a scale or axis mix-up.
                    assert check["rms_si"][i] == pytest.approx(check["sigma_si"][i], rel=0.12)
                ####
            ####
        ####
    ####
####


def test_two_level_register_keeps_gaps_and_excludes_references() -> None:
    rows = [model_coverage(r.device, r.profile) for r in load_ledger().reviews if r.decision != "reference"]
    assert all(r.physical_run_limit_s is None for r in rows)
    nominal = [r for r in rows if r.profile == "nominal"]
    assert {r.device for r in nominal} == {r.device for r in rows}
    assert all(r.scenario_kind or r.stress_kind for r in nominal)
    for record in rows:
        scenario = run_scenario(record.device, record.profile)
        stress = stress_case(record.device, record.profile)
        assert record.scenario_kind == (scenario.kind if scenario else None)
        assert record.stress_kind == (stress.kind if stress else None)
        if record.long_basis == "Isolated white input":
            assert record.profile in {"random_walk", "band_density"}
        ####
        assert record.long_basis != "Missing bias dynamics"
    ####
    assert {r.device for r in nominal if 1 in r.close_xyz_s} == {
        "ADIS16500", "ADIS16507-1", "ADIS16507-3", "ADIS16576-3",
    }
    assert model_coverage("ADIS16470").short_check == "Repeat disagreement"
    assert model_coverage("iphone_4").short_check == "Provisional"
    assert model_coverage("livox_horizon").source_device == "bmi088"
    assert model_coverage("hg5700ca01", "random_walk").long_basis == "Isolated white input"
    assert model_coverage("cat_3338538", "stochastic").draw_seed == 117
    with pytest.raises(ValueError, match="hardware"):
        model_coverage("ideal")
    ####
####


def test_numeric_paths_recover_original_figures_without_pdfs() -> None:
    import csv
    from research.allan.capture.figure_paths import verify_paths
    from research.allan.models.fit import Figure
    from io import StringIO
    from research.allan.models.window_fit import window_csv

    records = verify_paths()
    from research.allan.ledger import sources, load_ledger
    links = {row["sha256"] for row in csv.DictReader(StringIO(sources(load_ledger()))) if row["url"]}
    assert {p.sha256 for p in records} <= links
    assert len(records) == 27 and sum(len(p.strokes) for p in records) == 77
    assert sum(len(stroke) for p in records for strokes in p.strokes.values() for stroke in strokes) == 35167
    assert sum(len(Figure.model_validate(p.grids().points).tau_s) * len(p.strokes) for p in records) == 1485
    points = list(csv.DictReader(StringIO(window_csv())))
    assert len({(r["sha256"], r["figure"], r["axis"], r["tau_s"]) for r in points}) == len(points) == 960
    assert Counter(r["role"] for r in points) == {"slow fit": 360, "white fit": 120, "path check": 456, "2 h check": 24}
    for p in records:
        for axis in p.strokes:
            x, y, _ = p.coordinates(axis)
            for row in points:
                if (row["sha256"], int(row["figure"]), row["axis"]) != (p.sha256, p.figure, axis):
                    continue
                ####
                assert row["unit"] == p.unit and int(row["page"]) == p.page
                time = float(row["tau_s"])
                assert (time == 7200) == (row["role"] == "2 h check")
                assert x[0] <= np.log10(time) <= x[-1]
                expected = 10**np.interp(np.log10(time), x, y)
                assert float(row["deviation"]) == pytest.approx(expected, abs=5.1e-6)
            ####
        ####
    ####
####


def test_bounded_fit_keeps_both_prior_rejections_and_respects_the_figure_domain() -> None:
    import json
    from examples.catalog.allan import predictions
    from imu_error_model import ImuConfig
    from research.allan.models.growth import components
    from research.allan.models.run_scenarios import AXIS_FITS
    from research.allan.models.window_fit import verify_windows

    screens = json.loads(AXIS_FITS.read_bytes())
    verify_windows(screens)
    assert {d for d, r in screens.items() if r.get("window_passes")} == {"ADIS16477-2", "ADIS16477-3"}
    for d, row in screens.items():
        if "window_passes" not in row:
            continue
        ####
        assert not row["passes"] and not row["replay_passes"]
        case = run_scenario(d)
        if not row["window_passes"]:
            assert case is None
            continue
        ####
        assert case and case.kind == "window_fit" and case.allan_window_s == (0.1, 7200)
        assert case.changes_white_input and row["window_sensitive"]
        assert case.examples[-1].seconds == 7200 and case.physical_run_limit_s is None
        base, short = catalog[d].resolve(), short_noise_case(d)
        assert short
        doc = case.document
        config = ImuConfig(gyroscope=doc.gyroscope, accelerometer=doc.accelerometer)
        dev, var = predictions(config, doc.sample_period_s, window_s=case.allan_window_s)
        assert dev.tau == var.tau and (dev.tau[0], dev.tau[-1]) == case.allan_window_s
        for key, sensor in (("gyroscope", "gyro"), ("accelerometer", "accel")):
            cfg = getattr(doc, key)
            assert cfg.measurement_range == getattr(base.config, key).measurement_range
            assert cfg.noise_covariance == pytest.approx(np.array(getattr(short.document, key).noise_covariance))
            panel = row["panels"][sensor]
            scale = 648000 / np.pi if sensor == "gyro" else 1 / 9.80665e-6
            predicted = np.sqrt(sum(components(cfg, np.array([7200.])).values()))[:, 0] * scale
            for i, axis in enumerate("XYZ"):
                w = panel["axes"][axis]["window"]
                fit = w["models"][w["model"]]
                assert 1 < min(w["train_s"]) < max(w["train_s"]) < 7200
                assert not w["failures"] and fit["max_error"] <= 0.15
                assert predicted[i] / w["at_limit"] == pytest.approx(fit["endpoint_ratio"])
                for check in panel["simulation"]["estimates"]:
                    assert check["tau_s"] <= 7200
                    assert check["rms_si"][i] == pytest.approx(check["sigma_si"][i], rel=0.12)
                ####
            ####
        ####
    ####
####
