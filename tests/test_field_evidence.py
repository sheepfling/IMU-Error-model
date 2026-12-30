"""Regression checks for the separate recordings and ring-laser sensitivity report."""

from collections import Counter
from hashlib import sha256
from io import BytesIO
from math import pi
from pathlib import Path

import numpy as np
from pydantic import ValidationError
import pytest

from examples.catalog.field_studies import cross_checks
from imu_error_model import AxisConfig
from imu_catalog import catalog
from imu_catalog.qualification import model_guide
from examples.qualification.horizon import RUNS, WINDOWS
from research.allan.capture import field_units as units
from research.allan.capture.field_records import FieldData, Support
from research.allan.capture.independent import ROWS, blue_pixels, observations, replay, sample, support_chains
from research.allan.validation import events, field, stream_limits
from research.allan.validation.drift import interval
from research.allan.validation.forecast import Point
from imu_catalog.qualification.transitions import native_moments


def test_signed_lag_is_not_an_allan_interval_or_a_grade() -> None:
    rows = observations("nassar")
    assert len(rows) == 2
    for row in rows:
        panel = units.correlation(row)
        assert panel.record_s == 8 * 3600
        assert panel.lag_s[0] < 0 < panel.lag_s[-1]
        assert panel.device is None and panel.axis == "Z" and "tau_s" not in type(panel).model_fields
        assert np.all(np.array(panel.stroke_low) <= panel.stroke_high)
        assert min(panel.stroke_high) < -0.1 and max(panel.stroke_low) > 0.8
        assert panel.reported_correlation_s == {"gyro": 3600, "accel": 4800}[row["sensor"]]
        with pytest.raises(ValidationError):
            units.correlation(dict(row, pixels=row["pixels"][::-1]))
        ####
        with pytest.raises(ValueError):
            units.correlation(dict(row, pixels=[[1, 1, 1]]))
        ####
    ####
    pixels = np.zeros((4, 6, 3), dtype=np.uint8)
    pixels[0, :, 2] = 255
    pixels[1:3, 2, 2] = 200
    pixels[3, 3, :] = 220
    assert blue_pixels(pixels, [1, 1, 4, 3]) == [[2, 1, 2]]
####




def test_stream_regression_and_raw_units_are_replayable(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Missing source"):
        replay([tmp_path])
    ####
    t = np.arange(1, 10000) * 0.1
    scale = np.arange(1.0, 7.0)
    signals = scale / np.sqrt(t[:, None])
    buf = BytesIO()
    np.savetxt(buf, np.c_[t, signals])
    samples = sample(buf.getvalue())
    for i, item in enumerate(samples.values()):
        assert units.intercept(item["white_log_stats"], -0.5, 1.0) == pytest.approx(scale[i])
        np.testing.assert_allclose(item["whole_seconds_100_to_999"], signals[999::10, i])
    ####
    with pytest.raises(ValueError, match="six channels"):
        sample(b"1 2 3")
    ####
    data = units.digitize()
    assert len(ROWS) == 70 and list(data.boxi) == ["adis", "alphasense", "cpt7", "livox"]
    for stream, d in data.boxi.items():
        assert d.record_s is None and d.sequence_setting_s > 129600
        assert not d.devices if stream == "cpt7" else bool(d.devices)
        assert d.tau_s[-1] == pytest.approx(999.9)
        assert d.tau_s[0] == 0.1
        assert len(d.parameters) == 4
        for p in d.parameters:
            assert p.reported == pytest.approx(max(p.reconstructed_axes.values()), rel=1e-7, abs=0)
            assert (p.later_setting is not None) == (stream == "livox")
            assert p.conditional_scale == (stream == "livox" and p.field.startswith("accelerometer"))
            assert p.converted_original_si == pytest.approx(
                max(p.reconstructed_axes_si.values()), rel=1e-7, abs=0
            )
            assert p.si_unit.endswith("/√s" if p.field.endswith("walk") else "/√Hz")
            assert p.reported_unit.startswith("g/") is p.conditional_scale
            assert p.later_unit == (p.si_unit if stream == "livox" else None)
        ####
    ####
    assert data.system_only[0].system_order[-1] == "horizontal"
    assert data.system_only[0].devices == ("hg9900",)
    for row in observations("boxi"):
        stream = data.boxi[row["stream"]]
        source = row["values"]
        factor = pi / 180 if row["sensor"] == "gyro" else 9.806 if row["stream"] == "livox" else 1.0
        np.testing.assert_allclose(stream.deviation_si[row["sensor"]][row["axes"]], np.array(source) * factor)
    ####
####




def test_normalized_field_export_round_trips() -> None:
    data = units.digitize()
    exported = data.model_dump_json(exclude_unset=True)
    assert FieldData.model_validate_json(exported) == data
####


@pytest.mark.parametrize("case", [
    "duration", "missing_axis", "short_trace", "unit_change", "crossed_strokes", "wrong_support",
    "duplicate_term", "unknown", "system_unit", "negative_lag_scale", "missing_fit", "missing_key",
    "sample_rate", "unit_label", "setup_edition", "update_edition", "swapped_fit", "unexpected_revision",
])
def test_invalid_field_export_cannot_reach_scoring(case: str) -> None:
    payload = units.digitize().model_dump(mode="json")
    stream = payload["boxi"]["adis"]
    match case:
        case "duration":
            stream["record_s"] = stream["sequence_setting_s"]
        case "missing_axis":
            del stream["deviation_si"]["accel"]["Y"]
        case "short_trace":
            stream["event_panel"]["deviation_si"]["gyro"]["Z"].pop()
        case "unit_change":
            stream["parameters"][0]["original_to_si"] *= 10
        case "crossed_strokes":
            panel = payload["nassar"][0]
            panel["stroke_low"][0] = panel["stroke_high"][0] + 1
        case "wrong_support":
            stream["white_walk_support"]["gyro"]["Y"]["rows"].pop()
        case "duplicate_term":
            stream["parameters"].append(stream["parameters"][0])
        case "unknown":
            stream["extra"] = 1
        case "system_unit":
            payload["system_only"][0]["unit"] = "rad/s"
        case "negative_lag_scale":
            payload["nassar"][0]["reported_correlation_s"] = -1
        case "missing_fit":
            del stream["files"]["fit"]
        case "missing_key":
            del stream["files"]["setup"]["fields"]["imu_topic"]
        case "sample_rate":
            stream["sample_hz"] *= 2
        case "unit_label":
            stream["parameters"][0]["si_unit"] = "g/√s"
        case "setup_edition":
            stream["setup_sha256"] = stream["sha256"]
        case "update_edition":
            livox = payload["boxi"]["livox"]
            livox["files"]["update"]["sha256"] = livox["sha256"]
        case "swapped_fit":
            stream["files"]["fit"] = payload["boxi"]["alphasense"]["files"]["fit"]
        case "unexpected_revision":
            stream["files"]["update"] = payload["boxi"]["livox"]["files"]["update"]
        case _:
            raise AssertionError(case)
    ####
    with pytest.raises(ValidationError):
        FieldData.model_validate(payload)
    ####
####


def test_capture_refuses_mixed_editions_axes_and_ambiguous_units() -> None:
    notes, traces = observations("boxi_sources"), observations("boxi")
    first = traces[0]
    for replacements in [
        {"unit": "g"},
        {"quantity": "Allan variance"},
        {"sha256": "a" * 64},
        {"axes": "Y"},
        {"tau_s": [1, 2]},
        {"white_walk_rows": [2, 9, 9999]},
        {"white_walk_values": [0] * len(first["white_walk_rows"])},
    ]:
        with pytest.raises(ValueError):
            units._stream("adis", [first | replacements, *traces[1:]], notes)
        ####
    ####
    original = next(row for row in notes if row.get("stream") == "livox" and row["kind"] == "fit")
    with pytest.raises(ValueError, match="duplicated calibration"):
        units._stream("livox", traces, notes + [original])
    ####
    original["fields"]["accelerometer_noise_density"] = "0.01"
    with pytest.raises(ValidationError):
        units._stream("livox", traces, notes)
    ####
####




def test_single_jump_geometry_and_later_record_exclusion() -> None:
    # For a unit step, the two nonzero differences around the boundary
    # can be computed independently from a finite sequence of block means.
    for offset in (100, 110, 117):
        means = (np.arange(300) >= offset).reshape(-1, 20).mean(axis=1)
        assert np.linalg.norm(np.diff(means)) == pytest.approx(events.modulation(np.array([20.0]), offset)[0])
        for n in (300, 301):
            # Match the strict end condition of the published estimator, including exact multiples.
            x = (np.arange(n) >= offset).astype(float)
            averages = [x[i : i + 20].mean() for i in range(0, n - 20, 20)]
            reference = np.sqrt(0.5 * np.mean(np.diff(averages) ** 2))
            assert events.finite_step(np.array([2.0]), offset / 10, 10, n)[0] == pytest.approx(reference)
        ####
    ####
    with pytest.raises(ValueError, match="complete block"):
        events.finite_step(np.array([2.0]), 1, 10, 300)
    ####
    with pytest.raises(ValueError, match="sampling grid"):
        events.finite_step(np.array([2.0]), 10.05, 10, 300)
    ####
    record = units.digitize().boxi["adis"]
    result = events.diagnostic(record)
    offset = result.candidate_offset_s
    t = np.asarray(record.event_panel.tau_s[:300])
    observed = np.asarray(record.event_panel.deviation_si["accel"]["Z"][:300])
    # Scale is unknown. Verify the selected step against neighboring offsets in the timing search.
    candidates = offset + np.array([-4., -0.1, 0., 0.1, 4.])
    scaled = np.log(observed / np.sqrt(t)) - np.log(events.modulation(t, candidates[:, None]))
    assert np.argmin(np.std(scaled, axis=1)) == 2
    assert result.record_s is None and result.physical_run_limit_s is None
    assert result.train_s == (100, 399) and result.later_s == (400, 999)
    assert len(result.scores) == 12
    # Rank the alternative explanations on the same unseen bins for each axis.
    walk = {(r.sensor, r.axis): r.score for r in result.scores if r.model == "walk"}
    step = {(r.sensor, r.axis): r.score for r in result.scores if r.model == "one_step"}
    assert walk.keys() == step.keys() == {(s, a) for s in ("gyro", "accel") for a in "XYZ"}
    assert all(step[key].later_rms_decades < walk[key].later_rms_decades for key in step)
    panel = record.event_panel
    accel = panel.deviation_si["accel"]
    z = accel["Z"]
    changed = accel | {"Z": z[:300] + tuple(10 * y for y in z[300:])}
    revised_panel = panel.model_copy(update={"deviation_si": panel.deviation_si | {"accel": changed}})
    mutated = record.model_copy(update={"event_panel": revised_panel})
    test = events.diagnostic(mutated)
    assert result.candidate_offset_s == test.candidate_offset_s
    before = step["accel", "Z"]
    (after,) = (r.score for r in test.scores if (r.model, r.sensor, r.axis) == ("one_step", "accel", "Z"))
    assert before.amplitude_si == after.amplitude_si

    def amplitudes(probe: events.Diagnostic) -> dict[tuple[str, str, int], float]:
        """Index the fitted SI step size by channel, axis and assumed duration in seconds."""
        return {(r.sensor, r.axis, r.assumed_duration_s): r.score.amplitude_si for r in probe.count_sensitivity}
    ####

    assert amplitudes(result) == amplitudes(test)
    # A tenfold change translates every held-out residual by one decade.
    assert abs(after.later_rms_decades - 1) <= before.later_rms_decades
####


def test_step_advantage_does_not_transfer_to_other_streams() -> None:
    for stream, data in units.digitize().boxi.items():
        result = events.diagnostic(data)
        assert result.stream == stream and result.record_s is None
        fixed = [r for r in result.count_sensitivity if r.assumed_duration_s == data.sequence_setting_s]
        diffusion = {(v.sensor, v.axis): v.score.later_rms_decades for v in result.scores if v.model == "walk"}
        assert len(fixed) == len(diffusion) == 6
        for row in fixed:
            better = row.score.later_rms_decades < diffusion[row.sensor, row.axis]
            assert better == (stream == "adis")
        ####
        if stream == "adis":
            cases = {
                r.assumed_duration_s: r
                for r in result.count_sensitivity
                if r.sensor == "accel" and r.axis == "Z"
            }
            assert set(cases) == {10 * 3600, 18 * 3600, 36 * 3600, data.sequence_setting_s}
            t = np.asarray(data.event_panel.tau_s)
            observed = np.asarray(data.event_panel.deviation_si["accel"]["Z"])
            for duration, trial in cases.items():
                unit = events.finite_step(t, result.candidate_offset_s, data.sample_hz, duration * data.sample_hz)
                scale = np.exp(np.log(observed[t < 400] / unit[t < 400]).mean())
                assert trial.score.amplitude_si == pytest.approx(scale)
                ratio = scale * unit[t >= 400] / observed[t >= 400]
                assert trial.score.later_max_factor == pytest.approx(np.maximum(ratio, 1 / ratio).max())
            ####
            assert cases[data.sequence_setting_s].score.later_max_factor <= min(
                trial.score.later_max_factor for trial in cases.values()
            )
        ####
    ####
####




def test_signed_agreement_retains_bad_axes_and_reused_studies() -> None:
    report = field.comparisons(units.digitize())
    raw_counts = Counter(p.match for p in report.paired)
    whole = [row for row in report.scores if row.region == "all"]
    assert raw_counts
    assert raw_counts == {row.last.match: row.errors.count for row in whole}
    assert sum(row.errors.count for row in report.scores if row.region != "all") == len(report.paired)
    for p in report.paired:
        m = p.match
        assert m.physical_run_limit_s is None
        assert set(p.variances) == set(m.terms)
        assert p.predicted**2 == pytest.approx(sum(p.variances.values()), rel=1e-12, abs=0)
        assert m.uses_same_study == (m.study == "Hou" and m.sensor == "accel" and m.role == "growth")
        if m.role == "lag_trial":
            assert m.axis == "Z" and m.device in field.TACTICAL
            assert m.correlation_s in (3600, 4800)
            assert m.source_sha256 != m.lag_source_sha256
        ####
    ####
    by_key = {
        (m.device, m.study, m.sensor, m.axis, m.role): row for row in whole for m in (row.last.match,)
    }
    assert len(by_key) == len(whole)
    for grade in field.CPT7:
        for axis in "XYZ":
            row = by_key[(grade, "cpt7", "gyro", axis, "configured")]
            trace = (p for p in report.paired if p.match == row.last.match)
            last = max(trace, key=lambda p: p.observed.t)
            assert row.last_ratio == pytest.approx(last.predicted / last.observed.y)
            assert (row.last_ratio < 1) == (axis == "Y")
            assert not row.walk.feasible and row.last.match.record_s is None
        ####
    ####
    for source, sign in (("Hou", -1), ("Yi", 1)):
        key = ("hg1700ag58", source, "gyro", "Z")
        lag = by_key[(*key, "lag_trial")]
        nominal = by_key[(*key, "configured")]
        assert sign * (lag.errors.rms_decades - nominal.errors.rms_decades) > 0
    ####
####


def test_field_export_keeps_the_source_scope_and_si_conversions() -> None:
    pages = cross_checks(catalog)
    assert all(not key.startswith("hg5700") for key in pages)
    assert pages["livox_mid_360"]["profiles"]["m3dgr_experimental"] == "growth"
    assert "studies" not in pages["hg9900"]
    hou = pages["hg1700ag58"]["studies"]["Hou"]
    assert hou["links"]["gyro"] != hou["links"]["accel"]
    z = hou["gyro"]["Z"]
    assert z["last_complete_windows"] == 7
    assert z["display_observed"] == pytest.approx(z["last_observed_si"] * 180 / pi)
    assert z["configured"]["last_prediction_si"] / z["last_observed_si"] == pytest.approx(z["configured"]["last_ratio"])
    assert pages["hg1700ag58"]["studies"]["Yi"]["accel"]["Z"]["last_complete_windows"] == 2
    assert "lag_trial" not in hou["accel"]["X"]
####




def test_all_ring_laser_projections_agree_with_public_guide() -> None:
    data = units.digitize()
    rows = field.horizons(data)
    expected = {
        (name, sensor, role, hour)
        for name in field.RING_LASER
        for sensor in ("gyro", "accel")
        for role in (("configured", "growth", "lag_trial") if name in field.TACTICAL else ("configured", "growth"))
        for hour in field.HOURS
    }
    assert len(rows) == len(expected)
    assert {(r.device, r.sensor, r.role, r.window.requested_h) for r in rows} == expected
    assert {r.device for r in rows} == set(field.RING_LASER)
    assert {r.window.requested_h for r in rows} == {2, 4, 8, 12, 24}
    assert len({r.window.seed for r in rows}) == len(rows)
    guides = {k: model_guide(k) for k in field.RING_LASER}
    for r in rows:
        window = r.window
        g = guides[r.device]
        assert window.simulation_record_s == WINDOWS * window.tau_s
        assert window.physical_run_limit_s is None
        assert window.runs == RUNS and r.axis == "Z"
        for empirical, sigma in (
            (window.simulation_integral_rms, window.integral_sigma),
            (window.simulation_allan_rms, window.allan_deviation),
        ):
            assert abs((empirical / sigma) ** 2 - 1) < 6 * np.sqrt(2 / window.runs)
        ####
        if r.role == "lag_trial":
            continue
        ####
        cfg = g.selected.config if r.role == "configured" else g.extended.config if g.extended else None
        assert cfg and sha256(cfg.model_dump_json().encode()).hexdigest() == r.config_sha256
        for known, sigma in [(None, window.integral_sigma), (0.0, r.known_startup_sigma)]:
            run = g.project(window.requested_h * 3600, gyro_startup_rad_s=known, accel_startup_m_s2=known)
            case = run.extended if r.role == "growth" else run.selected
            assert case is not None
            vec = case.angle_rad if r.sensor == "gyro" else case.velocity_m_s
            assert sigma == pytest.approx(vec[2], rel=1e-13, abs=0)
        ####
    ####
####




@pytest.mark.parametrize("dt", [0.01, 0.005])
def test_chain_extrema_match_every_source_bin_and_sampled_covariance(dt: float) -> None:
    """Compare the compact test with direct propagation over the full, unreduced time grid."""
    white, drive = 0.05, 0.007
    tau = 0.1 * np.arange(1, 171)
    walk = AxisConfig(white_noise_density=white, bias_random_walk_density=drive)
    stationary = AxisConfig(white_noise_density=white, bias_std=drive * 60, bias_correlation_time=7200.0)

    def full(ch: AxisConfig) -> np.ndarray:
        return np.array([native_moments(ch, dt, round(t / dt)).allan_deviation[0] for t in tau])
    ####

    observed = full(walk) * (1 + 0.08 * np.sin(2 * tau))
    observed[119] *= 0.88
    lower, upper = support_chains(tau, observed)
    vertices = np.union1d(lower, upper)
    assert 119 in vertices and 2 < len(vertices) < len(tau)
    support = Support(
        rows=tuple((vertices + 1).tolist()), tau_s=tuple(tau[vertices].tolist()),
        deviation_si=tuple(observed[vertices].tolist()),
    )
    screen = stream_limits.Screen(sample_hz=1 / dt, original_rows=len(tau), tolerance_factor=1.25, n=white)
    for ch, drift in ((walk, False), (stationary, True)):
        values = full(ch)
        ratio = np.maximum(values / observed, observed / values)
        summary = stream_limits._discrepancy(screen, support, drive, drift)
        assert summary.worst_vertex_factor == pytest.approx(ratio[vertices].max())
        assert ratio.max() <= summary.source_max_factor_limit + 1e-10
        if not drift:
            assert ratio.max() == pytest.approx(summary.source_max_factor_limit)
        ####
    ####
    unit = full(AxisConfig(bias_random_walk_density=1.0)) ** 2
    base = white**2 / tau
    points = tuple(Point(t, v, v, v, 0.0) for t, v in zip(support.tau_s, support.deviation_si, strict=True))
    for k in (1.0, 1.10, 1.20, 1.25):
        result = interval(points, base[vertices], drive, robust=True, tolerance=k, native_period_s=dt)
        lo = max(0.0, float(np.max(((observed / k) ** 2 - base) / unit)))
        hi = float(np.min(((observed * k) ** 2 - base) / unit))
        assert result.feasible == (lo <= hi)
        assert result.required_min_si ** 2 == pytest.approx(lo, abs=1e-13)
        if hi >= 0:
            assert result.allowed_max_si is not None
            assert result.allowed_max_si ** 2 == pytest.approx(hi, abs=1e-13)
        else:
            assert result.allowed_max_si is None
        ####
    ####
    for kwargs in ({"native_period_s": 0.07}, {"native_period_s": 0}, {"tolerance": 0.9}):
        with pytest.raises(ValueError):
            interval(points, base[vertices], drive, robust=True, **kwargs)
        ####
    ####
    with pytest.raises(ValueError):
        support_chains(tau[::-1], observed)
    ####
####
