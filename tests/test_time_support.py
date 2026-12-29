"""Regression checks for evidence-aware selection and time limits."""

import json
import math
from importlib.resources import files

import numpy as np
import pytest

from examples.qualification.horizon import support
from imu_catalog import catalog
from imu_catalog.qualification import HorizonWarning, WalkCrossing, horizon_evidence, profile_scope, resolve_for_horizon
from research.allan.validation.qualification import build
from research.allan.validation.replay import compare


@pytest.mark.parametrize("device,profile", [("iphone_13_pro", "bias_walk"), ("iphone_xr", "bias_walk"),
                                              ("livox_avia", "m3dgr_experimental"), ("livox_mid_360", "m3dgr_experimental")])
def test_walk_crossings_against_native_innovation_weights(device: str, profile: str) -> None:
    from research.allan.validation.closeout import walk_times

    scope = profile_scope(device, profile)
    dt = scope.sample_period_s
    assert not profile_scope(device).gyro.walk_crossings
    rows = [r for r in walk_times() if r["device"] == device]
    assert len(rows) == 6
    for sensor, channel in (("gyro", scope.gyro), ("accel", scope.accel)):
        assert [c.axis for c in channel.walk_crossings] == list("XYZ")
        for c in channel.walk_crossings:
            assert isinstance(c, WalkCrossing)
            noise = channel.white_input_si(c.axis)
            assert noise and c.allan_s and c.integral_s
            record = next(r for r in rows if r["axis"] == c.axis and r["sensor"] == sensor)
            if device == "iphone_xr" and c.axis == "Y":
                assert record["provisional"]
                assert record["nearest_figure_check"] == ("close" if sensor == "accel" else "borderline")
            else:
                assert record["nearest_figure_check"] is None
            ####
            for seconds, field in ((c.allan_s, "allan_samples"), (c.integral_s, "integral_samples")):
                first = round(seconds / dt)
                assert first == record[field] and first * dt == seconds
                for n in (first-1, first):
                    # Weights of the innovations in two adjacent means or a single integral.
                    if field == "allan_samples":
                        weights = np.r_[np.arange(n), np.arange(n, 0, -1)]/n
                        walk_variance = .5 * c.drive_si**2 * dt * np.sum(weights**2)
                        white_variance = noise**2/(n*dt)
                    else:
                        weights = dt*np.arange(1, n+1)
                        walk_variance = c.drive_si**2 * dt * np.sum(weights**2)
                        white_variance = noise**2*n*dt
                    ####
                    assert (walk_variance >= white_variance) == (n == first)
                ####
            ####
        ####
    ####
####


def test_packaged_evidence_matches_review() -> None:
    compare(build(), json.loads(files("imu_catalog.qualification").joinpath("figures.json").read_bytes()), "figure index")
####


def test_baseline_is_preserved_and_warns() -> None:
    with pytest.warns(HorizonWarning, match="long-fit-v1"):
        result = resolve_for_horizon("sbg_pulse_80", averaging_s=7200)
    ####
    assert result.profile.config == catalog["sbg_pulse_80"].resolve().config
    assert result.issues
    source = support("sbg_pulse_80", "gyro", result.profile.config.gyroscope)
    assert source and 14 < source["axes"]["X"]["figure_over_prediction"] < 15
    with pytest.raises(ValueError, match="no screened Allan"):
        resolve_for_horizon("sbg_pulse_80", averaging_s=7200, mode="strict")
    ####
####


def test_screened_interpolation_distinct_from_run() -> None:
    result = resolve_for_horizon("sbg_pulse_80", "long-fit-v1", averaging_s=7200, mode="strict")
    assert not result.issues and result.limitations
    assert not result.profile.metadata.active
    source = support("sbg_pulse_80", "gyro", result.profile.config.gyroscope)
    assert source and 1 < source["axes"]["X"]["figure_over_prediction"] < 1.05
    with pytest.raises(ValueError, match="physical run"):
        resolve_for_horizon("sbg_pulse_80", "long-fit-v1", duration_s=7200, mode="strict")
    ####
    with pytest.raises(ValueError, match="outside digitized range"):
        resolve_for_horizon("ADIS16470", "long-fit-v1", averaging_s=7200, mode="strict")
    ####
    with pytest.raises(ValueError, match="outside digitized range"):
        resolve_for_horizon("sbg_pulse_80", "long-fit-v1", averaging_s=1, mode="strict")
    ####
    assert not resolve_for_horizon("sbg_pulse_80", "long-fit-v1", sensor="accel", averaging_s=1, mode="strict").issues
####


def test_unknown_does_not_pass_and_research_retains_issues() -> None:
    with pytest.raises(ValueError, match="No matching"):
        resolve_for_horizon("sbg_pulse_40_v2", "long-fit-v1", averaging_s=600)
    ####
    result = resolve_for_horizon("cat_3338538", averaging_s=7200, duration_s=7200, mode="research")
    assert not result.figure_ranges_s and not result.comparisons
    for message in ("proxy", "drift correlation", "physical run", "two adjacent", "No matched"):
        assert any(message in issue for issue in result.issues)
    ####
    for t in (0., -1., float("nan"), float("inf")):
        with pytest.raises(ValueError):
            resolve_for_horizon("ADIS16470", averaging_s=t)
        ####
    ####
####


def test_local_readings_override_pooled_score() -> None:
    for name in ("ADIS16500", "ADIS16501", "ADIS16507-2", "ADIS16507-3"):
        with pytest.raises(ValueError, match="gyro Y fit"):
            resolve_for_horizon(name, "long-fit-v1", averaging_s=7200, mode="strict")
        ####
        # The historical centerline matches. A one-point coordinate shift
        # can move Y beyond the tolerance at the right end of the bracket.
        scope = horizon_evidence(name, "long-fit-v1")
        assert any(a <= 7200 <= b for a, b in scope.primary_fit_intervals_s["accel"])
        assert not any(a <= 7200 <= b for a, b in scope.coordinate_fit_intervals_s["accel"])
        with pytest.raises(ValueError, match="sensitive to plot coordinates"):
            resolve_for_horizon(name, "long-fit-v1", averaging_s=7200, sensor="accel", mode="strict")
        ####
        result = resolve_for_horizon(name, "long-fit-v1", averaging_s=3600, sensor="accel", mode="strict")
        assert not result.issues
    ####
####


def test_every_offering_has_explicit_scope() -> None:
    for row in catalog.offerings():
        scope = horizon_evidence(row.device, row.profile)
        assert scope.note and scope.physical_run_limit_s is None
        assert not scope.screened_intervals_s
        check = resolve_for_horizon(
            row.device, row.profile, averaging_s=7200, mode="research", seed=117 if row.requires_seed else None
        )
        assert check.issues and check.figure_ranges_s == scope.figure_ranges_s
    ####
    for name in ("iphone_4", "iphone_xr", "iphone_13_pro"):
        scope = horizon_evidence(name)
        assert scope.source_record_s == (14400 if name == "iphone_xr" else 28800)
        assert bool(scope.figure_ranges_s) == (name != "iphone_13_pro")
        assert not scope.screened_intervals_s
    ####
    assert "suffix" in horizon_evidence("hg1930ca50").note
    assert horizon_evidence("livox_avia").basis == "proxy"
    assert horizon_evidence("livox_avia", "m3dgr_experimental").source_record_s is None
####


def test_compiled_intervals_agree_with_resolver() -> None:
    index = catalog.with_plugins()
    evidence = build()
    for device, study in evidence.items():
        if not study["document"]:
            continue
        ####
        scope = horizon_evidence(device, "long-fit-v1", index=index)
        assert scope.screened_intervals_s == horizon_evidence(device, index=index).alternative_intervals_s
        for sensor, channel in study["channels"].items():
            times = channel["tau_s"]
            intervals = scope.screened_intervals_s[sensor]
            probes = set(times)
            probes.update(a + (b - a) / 2 for a, b in zip(times, times[1:]))
            # Coordinate stress and independent measurements can move a
            # limit away from a primary tick. Check both sides of each bound.
            for span in intervals:
                for t in span:
                    probes.update((math.nextafter(t, 0.0), t, math.nextafter(t, math.inf)))
                ####
            ####
            for t in sorted(probes):
                accepted = any(a <= t <= b for a, b in intervals)
                result = resolve_for_horizon(
                    device, "long-fit-v1", averaging_s=t, sensor=sensor, mode="research", index=index
                )
                assert accepted == (not result.issues), (device, sensor, t, result.issues)
                if accepted:
                    local = result.comparisons[sensor]
                    assert local and all(case.status == "close" for case in local.values())
                ####
            ####
        ####
    ####
####


@pytest.mark.parametrize("device,tau,channel,eligible", [
    ("ADIS16470", 1000, "both", False),
    ("ADIS16470", 1000, "accel", True),
    ("ADIS16470", 7200, "both", False),
    ("ADIS16500", 7200, "gyro", False),
    ("ADIS16500", 3600, "accel", True),
    ("ADIS16500", 7200, "accel", False),
    ("ADIS16501", 100, "gyro", True),
    ("ADIS16501", 320, "gyro", False),
    ("sbg_pulse_80", 7200, "both", True),
    ("sbg_pulse_80", 86400, "both", False),
])
def test_fit_suggestion_requires_matching_time_and_sensor(device, tau, channel, eligible) -> None:
    result = resolve_for_horizon(device, averaging_s=tau, sensor=channel, mode="research")
    assert any("long-fit-v1" in issue for issue in result.issues) == eligible
    assert result.issues
####


def test_honeywell_duration_review() -> None:
    for device in catalog.search(manufacturer="Honeywell"):
        for row in device.offerings:
            check = resolve_for_horizon(row.device, row.profile, duration_s=86400, mode="research")
            assert not check.figure_ranges_s
            for key in ("gyro", "accel"):
                expected = "drift correlation" if device.identity.family in {"hg1700", "hg5700", "hg9900"} and row.profile == "nominal" else "white noise alone"
                assert any(f"{key} {expected}" in issue for issue in check.issues)
            ####
        ####
    ####
    gyro = resolve_for_horizon("hg5700ba01", sensor="gyro", duration_s=260, mode="research")
    accel = resolve_for_horizon("hg5700ba01", sensor="accel", duration_s=260, mode="research")
    assert "300 s is assumed. Check startup" in gyro.issues[0]
    assert "250 s is assumed. Test slower drift" in accel.issues[0]
    with pytest.raises(ValueError, match="white noise alone"):
        resolve_for_horizon("hg1930ca50", duration_s=1, mode="strict")
    ####
####


def test_duration_cases_follow_selected_profile_only() -> None:
    hardware = [d for d in catalog if catalog[d].identity.kind.value == "hardware"]
    assert len(hardware) == 81
    for device in hardware:
        base = catalog[device].resolve()
        for t in (7200, 14400, 28800, 43200, 86400):
            result = resolve_for_horizon(device, duration_s=t, mode="research")
            assert result.profile.config == base.config
            assert result.duration_cases and not result.comparisons
            assert any("No physical run" in msg for msg in result.issues)
            for case in result.duration_cases:
                sample = case.comparison_at(t)
                assert sample and abs(sample.seconds - t) <= base.sample_period_s / 2
                assert case.physical_run_limit_s is None and not case.document.metadata.active
                assert case.config.gyroscope == case.document.gyroscope
                assert case.config.accelerometer == case.document.accelerometer
                assert case.device == device and case.profile == "nominal"
                assert case.comparison_at(t + 1) is None
            ####
        ####
    ####
####


def test_run_contrast_never_transfers_to_a_fit_or_another_horizon() -> None:
    device = "sbg_pulse_80"
    fit = resolve_for_horizon(device, "long-fit-v1", averaging_s=7200, mode="strict")
    assert not fit.duration_cases
    with pytest.raises(ValueError, match="No physical run"):
        resolve_for_horizon(device, duration_s=7200, mode="strict")
    ####
    with pytest.warns(HorizonWarning, match="Integrated σ relative"):
        check = resolve_for_horizon(device, duration_s=86400, sensor="gyro")
    ####
    assert "accel XYZ" not in check.issues[-1]
    assert not resolve_for_horizon(device, duration_s=90000, mode="research").duration_cases
    assert not resolve_for_horizon("ideal", duration_s=3600, mode="research").duration_cases
    case, = check.duration_cases
    with pytest.raises(ValueError):
        case.comparison_at(float("nan"))
    ####
####
