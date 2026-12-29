"""Check evidence replay, separation of unqualified stress tests, and the full catalog join."""

from collections import Counter
from csv import DictReader
from io import StringIO
import json
import re
from math import radians, sqrt
from pathlib import Path

import numpy as np
import pytest
from pydantic import ValidationError

from research import captures
from examples.catalog.allan import density_covariance
from examples.qualification.horizon import WINDOWS, simulate_window, window
from imu_error_model import load_profile_document_stream
from imu_catalog import catalog
from imu_catalog.qualification import (
    StressCase, figure_comparison, load_ledger, model_coverage, repeated_studies, resolve_for_horizon, run_scenario,
    short_noise_case, stress_case,
)
from research.allan.capture import simulation_sources as external
from research.allan.capture import additional_figures, bmi085, bmi085_guides, pulse_visibility
from research.allan.validation import closeout
from research.allan.validation.replay import ENSEMBLE_RTOL
from imu_catalog.qualification.comparison import LOG_TOLERANCE
from imu_catalog.qualification.transitions import native_moments
from research.allan.horizons import timing_rows
from research.allan.models import stress_cases
from research.allan.models.growth import components


def test_paper_stress_example_reproduces_gyro_x_variances() -> None:
    """Recompute the three printed columns, including the ensemble statistic in squared degrees per second."""
    device = "ICM-42688-P"
    profile = catalog[device].resolve("nominal")
    case = stress_case(device, "nominal")
    assert case and case.kind == "drift_stress" and profile.sample_period_s == 0.001
    root = Path(__file__).resolve().parents[1]
    paper = (root / "docs/imu_error_model.tex").read_text(encoding="utf-8")
    table = paper.split(r"\label{tab:stress-example}", 1)[1].split(r"\bottomrule", 1)[0]
    rows = dict(re.findall(r"^\s*(1 s|10 min|1 h|24 h)\s*&(.+)$", table, re.MULTILINE))
    for label, seconds in (("1 s", 1), ("10 min", 600), ("1 h", 3600), ("24 h", 86400)):
        tau = np.array([float(seconds)])
        expected = [np.asarray(sum(components(axis, tau).values()))[0, 0] for axis in (
            profile.config.gyroscope, case.document.gyroscope,
        )]
        dt = profile.sample_period_s
        check = simulate_window(case.document.gyroscope, dt, round(seconds / dt), np.random.default_rng(37419))
        assert check.record_s == WINDOWS * seconds
        expected.append(check.rms[0, 0] ** 2)
        values = re.findall(r"([\d.]+)\\times10\^\{(-\d+)\}", rows[label])
        for (mantissa, exponent), variance in zip(values, expected, strict=True):
            # The last printed decimal defines the rounding bin. A seeded run can
            # differ by a few ulps across numerical libraries without changing the table.
            printed = float(mantissa) * 10 ** int(exponent)
            decimals = len(mantissa.partition(".")[2])
            half_unit = 0.5 * 10 ** (int(exponent) - decimals)
            assert printed == pytest.approx(variance * (180 / np.pi) ** 2, abs=half_unit, rel=2 * ENSEMBLE_RTOL)
        ####
    ####
####


def test_additional_studies_preserve_original_ordinates_and_calibration() -> None:
    book = additional_figures.additional()
    assert {k: sum(len(panel["samples"]["tau_s"]) for panel in v.values()) for k, v in book.items()} == {
        "iphone_4": 96, "bmi085": 93,
    }
    phone = captures.read(additional_figures.PHONE)
    for obs in repeated_studies("iphone_4"):
        trace = obs.traces[obs.axis]
        assert tuple(2.**e for e in range(-6, 10)) == trace.tau_s
        assert obs.record_s == 10000 and obs.sample_hz is None
        i = trace.tau_s.index(1.)
        label = phone["panels"][obs.sensor]["printed_at_one_second_xyz"]["XYZ".index(obs.axis)]
        assert trace.printed_values[i] == pytest.approx(label, rel=.05)
        factor = radians(.001) if obs.sensor == "gyro" else .00980665
        np.testing.assert_allclose(trace.observed_si, np.array(trace.printed_values)*factor, rtol=1.e-13)
    ####
    source = load_ledger().source(phone["url"], phone["sha256"])
    assert len(source.captures) == 2 and all(c.sha256 == phone["sha256"] for c in source.captures)
    oxford = captures.read(additional_figures.OXFORD)
    assert not oxford["complete_pdf"] and oxford["page_object"] == 860
    assert sum(len(s["xy_pt"]) for s in oxford["axes"].values()) == 8959
    for panel in repeated_studies("bmi085"):
        assert panel.sensor == "accel" and panel.sample_hz == 100 and panel.record_s == 10800
        assert not load_ledger().source(panel.url, panel.source_sha256).captures
    ####
    assert figure_comparison("bmi085", sensor="accel") is None
    assert model_coverage("iphone_4").short_check == "Provisional"
####


def test_oxford_markers_are_guide_parameters_separate_from_actual_paths() -> None:
    markers = list(bmi085_guides.coefficients())
    assert len(markers) == 6
    assert all(abs(m["marker_minus_guide_pt"]) < .001 for m in markers)
    assert [m["caption_time_s"] for m in markers] == [1]*3 + [3]*3
    np.testing.assert_allclose([m["value"] for m in markers],
                               [.0011608264, .0019059968, .00141184, 4.87965e-5, .0001215611, 3.61265e-5], rtol=2e-6)
    book = captures.read(additional_figures.OXFORD)
    assert not book["complete_pdf"] and book["pdf_page"] == 31
    rows = list(bmi085_guides.comparison())
    assert len(rows) == 186
    levels = {(m["parameter"], m["axis"]): m["value"] for m in markers}
    largest = {term: max(levels[term, axis] for axis in "XYZ") for term in ("N", "K")}
    assert {(r["basis"], r["axis"]) for r in rows} == {
        (basis, axis) for basis in ("individual", "largest") for axis in "XYZ"
    }
    for r in rows:
        xy = book["axes"][r["axis"]]["xy_pt"][r["path_vertex"]]
        reading = additional_figures.decode(book["y_grid_log10"], xy[1])
        assert r["measured_path_m_s2"] == pytest.approx(reading)
        t = r["averaging_s"]
        n, k = (levels[term, r["axis"]] if r["basis"] == "individual" else largest[term] for term in ("N", "K"))
        expected = sqrt(n**2 / t + k**2 * t / 3)
        assert r["combined_m_s2"] == pytest.approx(expected)
        assert r["modeled_over_reading"] == pytest.approx(expected / reading)
    ####
    z_axis = (r for r in rows if r["basis"] == "largest" and r["axis"] == "Z")
    assert max(z_axis, key=lambda r: r["averaging_s"])["modeled_over_reading"] > 1
    assert figure_comparison("bmi085", sensor="accel") is None
####


def test_normalized_bmi085_shapes_are_conditional_on_the_edition_and_scale() -> None:
    raw = captures.read(bmi085.FILE)
    assert sum(len(t["points"]) for p in raw["panels"] for t in p["traces"]) == 828
    for sensor in ("gyro", "accel"):
        t, relative, info = bmi085.replicated(sensor)
        assert relative.shape == (8, 23) and t[0] == .005 and t[-1] == 20971.52
        selected = (t >= .1) & (t <= 1.)
        np.testing.assert_allclose(np.mean(np.log(relative[:, selected]*np.sqrt(t[selected])), axis=1), 0., atol=1e-13)
        if sensor == "gyro":
            np.testing.assert_allclose(info["plotted_first_stroke_over_example"], 200., rtol=.002)
        ####
        result = bmi085.screening(sensor)
        f = result["models"]["F"]
        assert result["train_s"][-1] == 2621.44 and result["sparse_s"][0] == 5242.88
        assert len(f["omitted_trace_amplitudes"]) == 8
        assert f["held_out_rms"] < .07 < f["sparse_tail_rms"]
        assert f["held_out_rms"] < result["models"]["W"]["held_out_rms"]
        assert result["models"]["FR"]["held_out_rms"] > .8*f["held_out_rms"]
    ####
####


def test_default_scenarios_and_extrapolation_are_separate() -> None:
    totals: Counter[str] = Counter()
    for row in load_ledger().reviews:
        case = stress_case(row.device, row.profile)
        if not case:
            continue
        ####
        totals[case.kind] += 1
        assert StressCase.model_validate_json(case.model_dump_json()) == case
        assert case.physical_run_limit_s is None and case.allan_window_s is None
        assert not case.document.metadata.active and "stress_only" in case.document.metadata.tags
        other = run_scenario(row.device, row.profile)
        if case.kind in ("family_stress", "correlation_stress"):
            assert other and other.kind == "persistence" and not case.changes_white_input
        elif other:
            assert other.kind == "window_fit" and other.examples[-1].seconds == 7200
            assert other.document != case.document
        ####
        with pytest.raises(ValueError, match="No physical run"):
            resolve_for_horizon(row.device, row.profile, mode="strict", duration_s=86400)
        ####
        loaded = load_profile_document_stream(StringIO(case.document.model_dump_json()))
        assert case.document.gyroscope == loaded.config.gyroscope
        assert case.document.accelerometer == loaded.config.accelerometer
        base = catalog[row.device].resolve(row.profile)
        assert loaded.config != base.config and case.document.sample_period_s == base.sample_period_s
        for side in ("gyroscope", "accelerometer"):
            orig = density_covariance(getattr(base.config, side))
            new = density_covariance(getattr(loaded.config, side))
            assert case.changes_white_input == (not np.array_equal(orig, new))
        ####
    ####
    assert totals == {"figure_stress": 10, "shape_stress": 5, "class_stress": 4, "drift_stress": 2, "family_stress": 5,
                      "correlation_stress": 1}
    assert stress_case("hg5700ca01") is None and stress_case("livox_mid_360") is None
    assert stress_case("ADIS16475-1", "band_density") is None
    with pytest.raises(ValueError, match="Unknown profile"):
        stress_case("bmi085", "stochastic")
    ####
####


def test_transfer_uses_target_white_and_requires_the_reviewed_chip() -> None:
    for alias, donor in (("ouster_os1_rev_7_1", "icm_20948"), ("livox_horizon", "bmi088"),
                         ("intel_realsense_l515", "bmi085")):
        case = stress_case(alias)
        assert case and case.donor_device == donor and not case.traces
        assert "Installation" in case.warning
        for axis in (case.document.gyroscope, case.document.accelerometer):
            strength = np.sqrt(density_covariance(axis).diagonal())
            ratio = np.array(axis.flicker_bias_std)/strength
            np.testing.assert_allclose(ratio, ratio[0], rtol=1e-12)
        ####
    ####
    assert model_coverage("ouster_os1_rev_7_1").source_device == "iam_20680ht"
    assert model_coverage("ouster_os1_rev_7_1").stress_donor == "icm_20948"
    assert model_coverage("ouster_os1_rev_c").stress_donor is None
    c = stress_case("bmi085")
    assert c
    with pytest.raises(ValidationError):
        StressCase.model_validate(c.model_dump() | {"donor_device": None})
    ####
####


def test_axis_directions_and_mismatches_survive_serialization() -> None:
    adis = stress_case("ADIS16475-1")
    assert adis
    g = adis.document.gyroscope
    assert g.bias_correlation_time and 1500 < g.bias_correlation_time < 3000
    assert np.array_equal(np.asarray(g.bias_random_walk_density) > 0, [False, True, True])
    assert np.array_equal(np.asarray(g.bias_std) > 0, [True, False, False])
    parts = components(g, np.array([5600., 15000.]))
    fall = np.diff(np.sqrt(sum(parts.values())), axis=1) < 0
    assert fall[:, 0].tolist() == [True, False, False]
    assert max(t.tail_rms_decades for t in adis.traces) > .3
    assert run_scenario(adis.device) is None
    pulse = stress_case("sbg_pulse_40_v2")
    assert pulse and pulse.traces[0].white_samples_s[-1] < .06
    assert pulse.traces[0].slow_samples_s[0] > 5
    xsens = stress_case("xsens_mti_630")
    assert xsens and all(t.peak_decades > .15 for t in xsens.traces if t.axis == "X")
    assert next(t.model for t in xsens.traces if t.sensor == "accel" and t.axis == "X") == "W"
    with pytest.raises(ValidationError):
        StressCase.model_validate(adis.model_dump() | {"traces": adis.traces[:-1]})
    ####
####


def test_cross_build_roundoff_only_applies_to_the_simulated_estimate() -> None:
    from research.allan.validation.replay import ENSEMBLE_RTOL, compare

    # One-hour ADIS16475-1 X, same seed and configuration on macOS and Linux.
    original, replayed = 1.1282345556479877e-05, 1.1282345556324137e-05
    record = "checks/simulation/ADIS16475-1/nominal/gyro/3/"
    estimate = record + "simulated_allan_si/0"
    compare(replayed, original, estimate)
    for field in ("allan_si/0", "seconds", "integral_si/0"):
        with pytest.raises(ValueError, match="changed"):
            compare(replayed, original, record + field)
        ####
    ####
    with pytest.raises(ValueError, match="changed"):
        compare(original * (1 + 2 * ENSEMBLE_RTOL), original, estimate)
    ####
    with pytest.raises(ValueError, match="changed"):
        compare(1e-30, 0.0, estimate)
    ####
####


def test_native_integral_roundoff_is_limited_to_active_stationary_modes() -> None:
    from research.allan.validation.replay import DERIVED_RTOL, compare_scenarios, integral_rtol

    case = stress_case("ADIS16475-1")
    assert case
    dt = case.document.sample_period_s
    axis = case.document.accelerometer
    seconds = case.examples[-1].seconds
    assert integral_rtol(axis, dt, 1.) == DERIVED_RTOL
    assert integral_rtol(catalog[case.device].resolve().config.accelerometer, dt, seconds) == DERIVED_RTOL
    # The slowest active stationary pole is 10,000 s, even at 24 h.
    assert integral_rtol(axis, dt, seconds) == np.finfo(float).eps * 10_000 / dt
    saved = case.model_dump(mode="json")
    current = case.model_dump(mode="json")
    row = current["examples"][-1]
    row["scenario_accel_m_s"][0] *= 1 + 1.e-9
    compare_scenarios({"run": current}, {"run": saved}, "sensitivity")
    for key in ("accel_m_s", "scenario_accel_m_s"):
        different = case.model_dump(mode="json")
        different["examples"][-1][key][0] *= 1 + (1.e-9 if key == "accel_m_s" else 1.e-8)
        with pytest.raises(ValueError, match=key):
            compare_scenarios({"run": different}, {"run": saved}, "sensitivity")
        ####
    ####
    current["document"]["accelerometer"]["flicker_bias_std"][0] *= 1 + 1.e-9
    with pytest.raises(ValueError, match="flicker_bias_std"):
        compare_scenarios({"run": current}, {"run": saved}, "sensitivity")
    ####
####


def test_native_ensemble_replays_new_profiles_and_saved_estimates() -> None:
    from research import benchmarks
    from research.allan.validation.replay import compare, integral_rtol

    _, saved = stress_cases.build()
    reference = benchmarks.reviewed().sensitivity
    compare(benchmarks.sensitivity_samples(saved), reference.model_dump(mode="json"))
    setup = saved["methods"]
    assert setup["runs"] == reference.methods.runs and setup["windows"] == reference.methods.windows
    for ident, record in saved["simulation"].items():
        device, key = ident.split("/")
        case = stress_case(device, key)
        assert case and record["period_s"] == case.document.sample_period_s
        for sensor, cfg in (("gyro", case.document.gyroscope), ("accel", case.document.accelerometer)):
            for step, eg in zip(record[sensor], case.examples, strict=True):
                seconds = step["seconds"]
                assert seconds == eg.seconds and step["record_s"] == setup["windows"]*seconds
                expected = np.sqrt(sum(components(cfg, np.array([seconds])).values()))[:, 0]
                np.testing.assert_allclose(step["continuous_si"], expected, rtol=1e-11)
                np.testing.assert_allclose(step["allan_si"], expected, rtol=1e-5)
                reference = eg.scenario_gyro_rad if sensor == "gyro" else eg.scenario_accel_m_s
                np.testing.assert_allclose(
                    step["integral_si"], reference, rtol=integral_rtol(cfg, record["period_s"], seconds),
                    atol=0., err_msg=f"{ident} {sensor} {seconds:g} s",
                )
                total = np.sum(list(step["variance"].values()), axis=0)
                np.testing.assert_allclose(total, np.square([step["allan_si"], step["integral_si"]]), rtol=1.e-12)
                # Retain the existing six-sigma bound on variance of an average of Gaussian quadratic forms.
                sim = np.array([step["simulated_allan_si"], step["simulated_integral_si"]])
                assert np.max(abs(sim**2/total - 1)) <= 6 * sqrt(2/setup["runs"])
            ####
            last = record[sensor][-1]
            reproduced = window(cfg, record["period_s"], last["samples"], np.random.default_rng(setup["seed"]))
            # Factorizing near-singular aggregate covariance on different BLAS
            # builds can move a square root by order sqrt(machine epsilon).
            # Keep exact seed replay on the same build and the variance gate above.
            repeated = window(cfg, record["period_s"], last["samples"], np.random.default_rng(setup["seed"]))
            assert reproduced["rms"] == repeated["rms"]
            np.testing.assert_allclose(
                [last["simulated_allan_si"], last["simulated_integral_si"]],
                reproduced["rms"][:2], rtol=ENSEMBLE_RTOL, atol=0.,
            )
        ####
    ####
####


def test_two_level_register_partitions_every_identity_and_profile() -> None:
    records = closeout.rows()
    groups = closeout.families(records)
    offerings = {(item.device, item.profile) for item in catalog.offerings()}
    assert {(row["device"], row["profile"]) for row in records} == offerings
    assert len(records) == len(offerings)
    hardware = [r for r in records if r["decision"] != "reference"]
    expected = Counter((r["manufacturer"], r["family"]) for r in hardware)
    assert {(r["manufacturer"], r["family"]): r["profiles"] for r in groups} == expected
    assert sum(r["hardware"] for r in groups) == len({r["device"] for r in hardware})
    assert all(r["day_option"] == r["hardware"] and r["duration_qualified"] == 0 for r in groups)
    assert {r["long_option"] for r in records} == {
        "comparison", "bounded_and_stress", "stress_only", "configured", "isolation", "reference",
    }
    assert {(r["device"], r["profile"]) for r in records if r["short_case"]} == {
        (device, "nominal") for device in catalog if short_noise_case(device)
    }
    exports = closeout.snapshot()
    reviewed = list(DictReader(StringIO(exports[closeout.OFFERINGS])))
    assert [(r["device"], r["profile"]) for r in reviewed] == [(r["device"], r["profile"]) for r in records]
    assert len(list(DictReader(StringIO(exports[closeout.FAMILIES])))) == len(groups)
####


def test_stationary_bias_sensitivity_honors_figure_limits_and_walk_only_models() -> None:
    rows = list(timing_rows())
    timings = Counter(
        (row["device"], row["profile"], row["basis"], row["axis"], row["sensor"], row["nominal_seconds"])
        for row in rows
    )
    assert timings and set(timings.values()) == {2}
    assert {row["test_correlation_s"] for row in rows} == {3600, 43200}
    assert {row["nominal_seconds"] for row in rows} == {1, 60, 7200, 86400}
    assert all(r["basis"] != "reported" and r["stationary_rms"] > 0 for r in rows)
    assert max(r["seconds"] for r in rows if r["basis"] == "window_fit") == 7200
    for r in rows:
        assert r["seconds"] == r["sample_period_s"]*r["samples"]
        assert abs(r["seconds"] - r["nominal_seconds"]) <= r["sample_period_s"]/2
        assert r["test_deviation"] / r["basis_deviation"] == pytest.approx(r["deviation_ratio"])
        assert r["test_integral_sd"] / r["basis_integral_sd"] == pytest.approx(r["integral_sd_ratio"])
    ####
    case = next(r for r in rows if r["device"] == "hg5700ba01" and r["basis"] == "selected" and r["nominal_seconds"] == 86400
                and r["test_correlation_s"] == 43200 and r["sensor"] == "gyro")
    # Preserve stationary RMS and change only the restoring time in this sensor.
    reference = catalog[case["device"]].resolve(case["profile"]).config.gyroscope
    adjusted = reference.model_copy(update={"bias_correlation_time": case["test_correlation_s"]})
    index = "XYZ".index(case["axis"])
    for label, cfg in (("basis", reference), ("test", adjusted)):
        expected = native_moments(cfg, case["sample_period_s"], case["samples"])
        assert case[label + "_deviation"] == pytest.approx(expected.allan_deviation[index], rel=1e-10, abs=0)
        assert case[label + "_integral_sd"] == pytest.approx(expected.integral_sigma[index], rel=1e-10, abs=0)
    ####
    assert case["deviation_ratio"] > case["integral_sd_ratio"] > 1
####


def test_all_trace_checks_identify_structural_and_white_input_limits() -> None:
    rows = list(closeout.limits())
    expected = {
        (review.device, review.profile, panel.sensor, axis, group, label, panel.source_sha256)
        for review in load_ledger().reviews
        for panel, group, axis, label, _ in closeout.panels(review.device, review.profile)
    }
    assert len(rows) == len(expected)
    assert {
        (r["device"], r["profile"], r["sensor"], r["axis"], r["study"], r["trace"], r["source_sha256"])
        for r in rows
    } == expected
    assert {r["conflict"] for r in rows if r["study"] == "primary"} == {None, "fixed_white", "additive_shape"}
    for row in rows:
        if row["min_shape_error_decades"] > LOG_TOLERANCE:
            assert row["conflict"] == "additive_shape"
            start, end = row["pair_start_s"], row["pair_end_s"]
            assert start is not None and end is not None and start < end
        elif (row["min_white_error_decades"] or 0) > LOG_TOLERANCE:
            assert row["conflict"] == "fixed_white" and row["white_time_s"] is not None
        else:
            assert row["conflict"] is None
        ####
    ####
    # Many thin traces from the same source cannot be counted as that many studies.
    repeated = [r for r in rows if r["device"] == "ADIS16470" and r["study"] != "primary"]
    assert len({r["source_sha256"] for r in repeated}) == 1
    assert any(r["conflict"] == "fixed_white" for r in repeated)
    assert all(r["white_si"] is not None or r["min_white_error_decades"] is None for r in rows)
####


def test_short_pulse_readings_are_replayable_without_inventing_a_hidden_axis() -> None:
    book = captures.read(pulse_visibility.DATA)
    records = list(pulse_visibility.readings())
    assert Counter(r["basis"] for r in records) == {"additional": 53, "endpoint check": 12}
    assert len({(r["sha256"], r["axis"], r["x_px"]) for r in records}) == 65
    assert all(.1 <= r["averaging_s"] <= 1 and r["deviation_si"] > 0 for r in records)
    panels = book["panels"]
    for source in pulse_visibility.figures():
        span = pulse_visibility.limits(source.figure.log_ticks, source.clip.frame_px)
        panel = panels[source.figure.sha256]
        assert span.first == panel["first_x_px"] and span.last == panel["last_x_px"]
        assert sorted(source.reserved) == panel["previous_x_px"]
    ####
    assert len(panels) == 6 and sum(len(a["score"]) for p in panels.values() for a in p["axes"].values()) == 5457
    for digest, panel in panels.items():
        for label, data in panel["axes"].items():
            extra = data["extra_x_px"]
            assert all(abs(x-y) >= 25 for x in extra for y in panel["previous_x_px"])
            assert all(y-x >= 25 for x, y in zip(extra, extra[1:]))
            for x in extra:
                i = x-panel["first_x_px"]
                assert data["score"][i-1:i+2] == [25]*3
                assert any(r["sha256"] == digest and r["axis"] == label and r["x_px"] == x for r in records)
            ####
        ####
    ####
####


def test_pulse_reading_rejects_changed_provenance(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    book = captures.read(pulse_visibility.DATA)
    first = next(iter(book["panels"].values()))
    first["devices"] = ["unreviewed_variant"]
    modified = tmp_path / "pulse_columns.json"
    captures.write(modified, book)
    monkeypatch.setattr(pulse_visibility, "DATA", modified)
    with pytest.raises(ValueError, match="Changed Pulse references"):
        list(pulse_visibility.readings())
    ####
####


def test_short_window_keeps_gaps_endpoints_and_matching_limits_distinct() -> None:
    rows = list(closeout.short_windows())
    assert Counter(
        (r["device"], r["profile"], r["sensor"], r["axis"], r["study"], r["trace"]) for r in rows
    ) == Counter(
        (r["device"], r["profile"], r["sensor"], r["axis"], r["study"], r["trace"]) for r in closeout.limits()
    )
    main = [r for r in rows if r["study"] == "primary"]
    for reading in main:
        count = reading["registered_points"] + reading["extra_points"]
        assert (reading["selected_check"] == "outside") == (count == 0)
        if reading["selected_check"] == "single point":
            assert count == 1
        ####
        if reading["selected_check"] == "close samples":
            assert count >= 2 and not reading["wide_gaps"] and not reading["endpoint_sensitive"]
            peak = reading["selected_peak_decades"]
            assert peak is not None and peak + reading["reading_allowance_decades"] <= LOG_TOLERANCE
        ####
    ####
    assert all(r["first_s"] is not None and .1 <= r["first_s"] <= r["last_s"] <= 1 for r in rows if r["last_s"] is not None)
    assert all(r["minimum_white_peak_decades"] is None for r in rows if r["registered_points"]+r["extra_points"] < 2)
    for d in ("sbg_pulse_80", "sbg_pulse_80_oem", "sbg_pulse_40_v2"):
        gyro = {r["axis"]: r for r in main if r["device"] == d and r["sensor"] == "gyro" and r["profile"] == "nominal"}
        assert gyro["X"]["first_s"] is None and gyro["X"]["selected_peak_decades"] is None
        for axis in "YZ":
            r = gyro[axis]
            assert r["selected_check"] == "mismatch" and r["wide_gaps"] == 0
            assert r["minimum_white_peak_decades"] is not None
            if d == "sbg_pulse_40_v2":
                assert r["extra_points"] == 4 and r["minimum_white_peak_decades"] < .005
            else:
                assert r["extra_points"] == 6 and .224 < r["minimum_white_peak_decades"] < .226
            ####
        ####
    ####
####


def test_independent_endpoint_error_stays_a_diagnostic() -> None:
    from research.allan.models import endpoint

    points = endpoint.interleaved()
    assert set(points) == {"Y", "Z"}
    assert all(len(t) == 11 and np.all(np.diff(t) > 0) for t, _ in points.values())
    stats = endpoint.sanity_check()
    observed = [stats[k] for k in ("increment", "lag_one", "allan_factor", "integral_factor")]
    np.testing.assert_allclose(observed, (2., -1., 3., 2.), atol=.04)
    saved = endpoint.build()
    assert len(saved["panels"]) == 4
    for study in saved["panels"]:
        device, axis = study["device"], study["axis"]
        panel = figure_comparison(device, sensor=study["sensor"])
        assert panel and panel.source_sha256 == study["source_sha256"]
        t = np.asarray(study["tau_s"])
        baseline = study["models"]["nominal"]
        combined = np.asarray(panel.axes[axis].predicted_si)**2 + 3*(baseline["endpoint_std_si"]/t)**2
        np.testing.assert_allclose(combined, np.square(baseline["prediction_si"]), rtol=1.e-13, atol=0.)
        if device == endpoint.PULSE:
            assert axis in ("Y", "Z")
            assert not set(t).intersection(points[axis][0])
            row = study["models"]["experimental"]
            assert .000005 < row["endpoint_std_si"] < .000007
            assert row["supplement"]["peak_with_reading_margin"] < .04
            assert row["after_one_s"]["peak_with_reading_margin"] < .12
            assert baseline["after_one_s"]["peak_with_reading_margin"] > 1.
            assert stress_case(device) is None
        else:
            assert study["models"]["figure_stress"]["early"]["peak_with_reading_margin"] > .15
        ####
    ####
####


def test_simulation_overlay_rejects_mixed_grids() -> None:
    from research.benchmarks import Simulation

    step = dict(seconds=1, simulated_allan_si=[0, 1, 2])
    late = dict(step, seconds=3)
    for second in ([step], [late, step], [step, step], [step, dict(late, seconds=4)]):
        with pytest.raises(ValueError):
            Simulation.model_validate(dict(period_s=0.01, gyro=[step, late], accel=second))
        ####
    ####
####


def test_iilabs_rejects_misidentified_guides_and_reversed_spans() -> None:
    from research.lidar.xsens_curves import Panel, panels

    gyro = panels()["gyroscope"]
    changed = gyro.model_dump(mode="json")
    changed["strokes"]["X"]["xy_span_pixels"][0][1:] = [100, 80]
    for invalid in (changed, dict(gyro.model_dump(), unit="m/s²")):
        with pytest.raises(ValueError):
            Panel.model_validate(invalid)
        ####
    ####
####


def test_iilabs_fit_guide_is_separate_from_the_six_axis_readings() -> None:
    from research.lidar import xsens_curves

    saved = xsens_curves.build()["panels"]
    for key, panel in (
        ("gyroscope", figure_comparison("xsens_mti_630", sensor="gyro")),
        ("accelerometer", figure_comparison("xsens_mti_630", sensor="accel")),
    ):
        report = saved[key]
        assert panel and report["sha256"] == panel.source_sha256
        assert report["alternating_peak_decades"] < .007
        for kind in ("white", "walk"):
            assert report["guides"][kind]["mean"] == pytest.approx(report[kind], rel=.002)
        ####
        for axis, row in report["against_observations"].items():
            assert row["points"] == len(panel.axes[axis].tau_s)
            assert row["tau_s"] == list(panel.axes[axis].tau_s)
            assert row["observed"] == list(panel.axes[axis].printed_values)
            assert row["peak_decades"] > .2
        ####
    ####
    x = saved["gyroscope"]["against_observations"]["X"]["shape"]
    for trace in (x["original"], x["column_spans"]):
        zero, one, two = trace["bound_decades"]
        assert zero > one > .15 > two
    ####
####


def test_coefficient_cells_keep_reported_errors_and_absences() -> None:
    from research.allan.models import hg1700
    from research.allan.capture import tabulated

    tables = tabulated.load()
    assert sum(c is not None for tab in tables.values() for r in tab["cells"].values() for c in r.values()) == 146
    assert tabulated.values("Yi-B.15", "K") == (None, None)
    assert tabulated.values("Yi-B.7", "K") == (.0000239, .0000278, .0000240, None, None, None)
    assert tabulated.values("Yi-B.12", "K") == (None,) * 6
    z = tables["Hou-5.4"]["cells"]["Z"]["accel_K"]
    assert z["token"] == "3.3514±1.1180" and z["plus_minus"] == 1.1180
    assert len(z["box_pt"]) == 4
    assert tabulated.values("Lethander-6", "CGMWM chi-square") == (98.13, 90.13, 99.12)
    data = hg1700.inputs()
    assert data["Hou"]["accel"]["K"][2] == pytest.approx(3.3514 / (3600 * 60))
    assert data["Hou"]["gyro"]["N"][0] == pytest.approx(radians(.0936) / 60)
    # A seven-day series of quantization estimates does not describe a continuous run.
    assert len(tabulated.values("Hou-5.3", "X")) == 8
####


def test_sorted_json_preserves_table_axes_units_and_missing_cells(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from research.allan.capture import tabulated

    source = captures.read(tabulated.PATH)
    reference = list(tabulated.cell_rows())
    path = tmp_path / "coefficients.json"
    captures.write(path, json.loads(json.dumps(source, sort_keys=True)))
    monkeypatch.setattr(tabulated, "PATH", path)
    ordered = list(tabulated.cell_rows())
    # Sorting the register can change table order but never the order of rows or columns in a table.
    assert sorted(ordered, key=lambda x: x["study_table"]) == sorted(reference, key=lambda x: x["study_table"])
    assert len(ordered) == 195 and sum(i["reported"] for i in ordered) == 146
    for item in ordered:
        assert bool(item["token"]) == bool(item["cell_box_pt"]) == item["reported"]
        assert item["unit"] and item["url"].endswith("#page=" + str(item["pdf_page"]))
        if item["study_table"] == "Hou-5.4" and item["column"] == "accel_K":
            assert item["unit"] == "(m/s/h)/√h" and item["printed_plus_minus"]
        ####
    ####
    del source["tables"]["Yi-B.7"]["cells"]["gyro_Y"]["K"]
    captures.write(path, source)
    with pytest.raises(ValueError, match="Corrupt table layout"):
        tabulated.load()
    ####
####


def test_thermal_coordinate_export_keeps_rejected_markers_and_unknown_units() -> None:
    from examples.catalog.family_studies import calibration_readings, grade_calibration

    rows = list(calibration_readings())
    assert Counter(r["status"] for r in rows) == {"retained": 338, "units unspecified": 47, "excluded": 34}
    for row in rows:
        if row["status"] == "excluded":
            assert row["printed_x"] is None and row["printed_y"] is None
        elif row["status"] == "units unspecified":
            assert row["part"] == "HG1700AG90" and not row["x_unit"] and not row["y_unit"]
        else:
            assert row["part"] == "HG5700AA01" and row["x_unit"] == "°C" and row["y_unit"]
        ####
    ####
    for panel in grade_calibration()["hg5700aa01"]["panels"]:
        for name, points in panel["series"].items():
            selected = [[r["printed_x"], r["printed_y"]] for r in rows if
                        r["status"] == "retained" and r["figure"] == panel["figure"] and r["series"] == name]
            assert selected == points
        ####
    ####
####


def test_external_simulations_cannot_replace_hardware_specs() -> None:
    register = external.load()
    entries = register.cells
    borrowed = [r for r in entries if r.token.endswith("#")]
    assert {r.field for r in borrowed} == {"gyro bandwidth", "accel bandwidth", "VRW", "frequency"}
    assert all(r.role == "copied from HG1700" and r.hardware == "HG9900" for r in borrowed)
    assert all(r.study in register.sources and r.box_pt and r.unit for r in entries)
    vector = [r for r in entries if r.component]
    assert [r.value for r in vector] == [.00208, .0015, .0015]
    assert all(r.hardware == "HG1930" and r.field == "gyro white" for r in vector)
    assert [r.value for r in entries if r.study == external.BRODY and r.field == "accel white"
            and r.hardware == "HG9900"] == [0.]
    assert external.Inputs.model_validate_json(register.model_dump_json()) == register
    assert {(r["url"], r["token"]) for r in external.rows()} == {(r.url, r.token) for r in entries}
####


@pytest.mark.parametrize("field,value", [
    ("value", 0.), ("token", "601"), ("unit", "ms"), ("component", 0), ("box_pt", (0, 0, 1, 1)),
    ("role", "observed"), ("unexpected_field", True),
])
def test_processing_input_rejects_invalid_boundary_data(field: str, value: object) -> None:
    cell = next(c for c in external.load().cells if c.study == external.NAVLAB and c.field == "gyro correlation time")
    with pytest.raises(ValidationError):
        external.Cell.model_validate(cell.model_dump() | {field: value})
    ####
####


def test_hg9900_processing_assumptions_change_only_timing() -> None:
    base = catalog["hg9900"].resolve()
    readings = [r for r in external.load().cells if r.study == external.NAVLAB]
    assert {(r.pdf_page, r.table, r.hardware, r.role) for r in readings} == {(3, 1, "HG9900", "processing assumption")}
    assert {r.field: r.value for r in readings if r.unit == "s"} == {
        "gyro correlation time": 600., "accel correlation time": 1200.,
    }
    comparison = external.hg9900_timing("hg9900", base, study=external.NAVLAB)
    assert comparison["gyroscope"] == base.config.gyroscope.model_copy(update={"bias_correlation_time": 600.})
    assert comparison["accelerometer"] == base.config.accelerometer.model_copy(update={"bias_correlation_time": 1200.})
    with pytest.raises(ValueError):
        external.hg9900_timing("hg9900", base, study=external.FLARE)
    ####
    assert base == catalog["hg9900"].resolve()
####


def test_hg9900_alternate_simulation_retains_its_scope() -> None:
    case = stress_case("hg9900")
    base = catalog["hg9900"].resolve()
    assert case and case.kind == "correlation_stress" and not case.changes_white_input
    assert case.document.sample_period_s == base.sample_period_s == 1 / 300
    assert base.config.accelerometer.white_noise_density and not case.traces
    assert external.DOCUMENTS[external.BRODY].url in [str(s.url) for s in case.document.metadata.sources]
    for label, cfg in external.hg9900_timing("hg9900", base).items():
        original = getattr(base.config, label)
        assert original.bias_correlation_time == 3600.
        assert getattr(case.document, label) == cfg == original.model_copy(update={"bias_correlation_time": 100.})
    ####
    for d in ("hg5700ca01", "hg1930ca50", "bmi088"):
        with pytest.raises(ValueError, match="reviewed nominal"):
            external.hg9900_timing(d, catalog[d].resolve())
        ####
    ####
    bad = case.model_dump()
    bad["document"]["accelerometer"]["white_noise_density"] = 0.
    with pytest.raises(ValidationError, match="correlation times"):
        StressCase.model_validate(bad)
    ####
    # A shorter correlation time changes direction between minutes and hours.
    for eg, ratio in zip(case.examples, [1.801, 4.870, 1.596, None, .267, None, None, None, .172], strict=True):
        if ratio is None:
            continue
        ####
        n = round(eg.seconds / base.sample_period_s)
        v = [window(cfg, base.sample_period_s, n, np.random.default_rng(37419))["sigma"]
             for cfg in (base.config.accelerometer, case.document.accelerometer)]
        assert v[1][0][0] / v[0][0][0] == pytest.approx(ratio, abs=.0006)
        np.testing.assert_allclose(v[1][1], eg.scenario_accel_m_s, rtol=1e-12)
        if eg.seconds == 7200:
            assert eg.scenario_accel_m_s[0] / eg.accel_m_s[0] == pytest.approx(.810, abs=.001)
        ####
    ####
####


def test_hg1700_stress_stays_separate_and_replays_family_evidence() -> None:
    from research.allan.models import hg1700

    diagnostic = hg1700.build()
    assert diagnostic["selected_accel_k"] == pytest.approx(1.1572/216000)
    assert len(diagnostic["panels"]) == 12
    for d in hg1700.GRADES:
        comparison, stress = run_scenario(d), stress_case(d)
        assert comparison and stress
        assert comparison.kind == "persistence" and stress.kind == "family_stress"
        assert stress.document.gyroscope == comparison.document.gyroscope
        assert not stress.document.gyroscope.bias_random_walk_density
        a = stress.document.accelerometer
        assert a.bias_random_walk_density == diagnostic["selected_accel_k"]
        assert a.turn_on_bias_std == comparison.document.accelerometer.turn_on_bias_std
        assert a.bias_correlation_time is None and not a.flicker_bias_std and not a.bias_std
        assert not stress.traces and stress_case(d, "random_walk") is None
        for panel in diagnostic["panels"]:
            keys = panel["grade_sensitivity"][d]
            cfg = stress.document.gyroscope if panel["sensor"] == "gyro" else a
            t = np.array(panel["tau_s"])
            expected = np.sqrt(sum(components(cfg, t).values()))["XYZ".index(panel["axis"])]
            record = panel["curves"][keys["family_stress"]]
            np.testing.assert_allclose(record["predicted_si"], expected, rtol=1.e-12)
            assert panel["grade"] is None
            if panel["sensor"] == "accel":
                nominal = panel["curves"][keys["nominal"]]["middle"]["rms_decades"]
                assert record["middle"]["rms_decades"] < nominal
                # The study at the other temperature treatment still disagrees.
                if panel["study"] == "Yi":
                    assert record["middle"]["rms_decades"] > .35
                ####
            ####
        ####
    ####
    with pytest.raises(ValueError, match="nominal input"):
        hg1700.candidate("hg1700ag58", catalog["hg1700ag59"].resolve())
    ####
    for d in ("hg5700aa01", "hg9900"):
        assert (stress_case(d) is None) == (d == "hg5700aa01")
        with pytest.raises(ValueError, match="HG1700 grade"):
            hg1700.candidate(d, catalog[d].resolve())
        ####
    ####
####
