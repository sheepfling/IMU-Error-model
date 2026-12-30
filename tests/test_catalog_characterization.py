"""Require a complete replay and keep cross-study failures distinct from grade evidence."""

from collections import Counter
from collections.abc import Iterator
import csv
from dataclasses import replace
from hashlib import sha256
from io import BytesIO, StringIO
import json
from zipfile import ZipFile

import numpy as np
import pytest

from examples.catalog.family_studies import family_data
from imu_error_model import AxisConfig, load_profile_document_stream
from imu_catalog import catalog
from imu_catalog.qualification import LocalComparison, model_guide
from imu_catalog.qualification.comparison import LOG_TOLERANCE
from research import characterization
from research.allan.models.hg1700 import GRADES
from research.allan.validation.secondary import envelope
from research.allan.validation import family_transfer as transfer
from research.characterization import Settings, figure_status
from research.ingestion import review
from research.run_review import inspect_profile


def test_cross_study_check_uses_only_training_ordinates(monkeypatch: pytest.MonkeyPatch) -> None:
    groups = {"hg1700": list(GRADES)}
    original = transfer.challenge(groups)
    assert Counter((r["training"], r["sensor"]) for r in original) == Counter(
        (name, sensor) for name in ("Hou (2004)", "Yi (2007)") for sensor in ("gyro", "accel")
    )
    for row in original:
        squared = [np.mean(np.log10(np.asarray(trace["predicted_si"]) / trace["observed_si"])**2)
                   for trace in row["transfer"]["axes"].values()]
        assert row["transfer"]["rms_decades"] == pytest.approx(np.sqrt(np.mean(squared)))
        assert row["source_sha256"] != row["target_sha256"]
        assert row["tested_suffix"] is row["physical_run_limit_s"] is None
        assert not row["transfer"]["clear"]
        assert row["transfer"]["rms_decades"] > LOG_TOLERANCE
        assert set(row["grade_baselines"]) == set(GRADES)
        train = row["calibration"]["axes"]
        for trace in row["transfer"]["axes"].values():
            assert max(t["tau_s"][0] for t in train.values()) <= min(trace["tau_s"])
            assert max(trace["tau_s"]) <= min(t["tau_s"][-1] for t in train.values())
        ####
    ####
    decode = transfer.family_paths

    def altered(study: dict, panel: dict, sensor: str) -> dict:
        paths = decode(study, panel, sensor)
        if study["label"] == "Yi (2007)":
            return {k: replace(p, observed=p.observed * 2) for k, p in paths.items()}
        ####
        return paths
    ####

    monkeypatch.setattr(transfer, "family_paths", altered)
    for before, after in zip(original, transfer.challenge(groups), strict=True):
        if before["withheld"] == "Yi (2007)":
            assert before["selection"] == after["selection"]
            assert before["config"] == after["config"]
            assert before["transfer"]["rms_decades"] != after["transfer"]["rms_decades"]
        ####
    ####
    studies = family_data()
    monkeypatch.setattr(transfer, "family_data", lambda: [studies[0], studies[0]])
    with pytest.raises(ValueError, match="Duplicate study"):
        transfer.challenge(groups)
    ####
####


def test_distinguish_missing_and_provisional_matching_axes() -> None:
    record = review().profiles["bmi088", "huang_experimental"]
    rows = [p for p in inspect_profile(record, windows=(7200,)).projections if p.key.role == "configured"]
    assert figure_status(rows) == {"close": 6}
    rows[0] = replace(rows[0], provisional=True)
    rows[1] = replace(rows[1], point=LocalComparison("close", edge_sensitive=True))
    rows[2] = replace(rows[2], point=None)
    assert figure_status(rows) == {"close": 3, "edge sensitive": 1, "no matched axis": 1, "provisional": 1}
    with pytest.raises(ValueError):
        figure_status(rows[:-1] + [rows[0]])
    ####
    with pytest.raises(ValueError):
        figure_status([*rows[:-1], replace(rows[-1], key=rows[-1].key._replace(requested_s=14400))])
    ####
####


def test_directional_bound_uses_covariance_and_independent_variances() -> None:
    axis = AxisConfig(
        noise_covariance=((2., 1., 0.), (1., 2., 0.), (0., 0., 2.)), bias_random_walk_density=.1,
    )
    times = np.array([1., 7., 20., 300.])
    low, high = envelope(axis, times)
    np.testing.assert_allclose(low**2, 1 / times + .01 * times / 3)
    np.testing.assert_allclose(high**2, 3 / times + .01 * times / 3)
####


@pytest.fixture(scope="module")
def package(tmp_path_factory: pytest.TempPathFactory) -> Iterator[ZipFile]:
    """Build the smallest endpoint study once. Every check reads the actual distributed files."""
    output = tmp_path_factory.mktemp("characterization") / "check"
    output.mkdir()
    (output / "unrelated.json").write_text("{}")
    with ZipFile(characterization.publish(output, settings=Settings(hours=(2, 24), board_runs=512))) as archive:
        assert "unrelated.json" not in archive.namelist() and (output / "unrelated.json").exists()
        assert not any(f.endswith((".pdf", ".png")) for f in archive.namelist())
        yield archive
    ####
####


@pytest.mark.parametrize("hours", [(2,), (24,), (2, 24, 24), (24, 2), (2, 3, 24)])
def test_report_rejects_malformed_windows(hours: tuple[int, ...]) -> None:
    with pytest.raises(ValueError):
        Settings(hours=hours)
    ####
####


def read(archive: ZipFile, name: str) -> list[dict[str, str]]:
    """Read exported field names and cell text in row order, retaining empty cells."""
    return list(csv.DictReader(StringIO(archive.read(name + ".csv").decode())))
####


def test_characterization_coverage_and_shape(package: ZipFile) -> None:
    shapes = read(package, "curve_shapes")
    assert Counter((r["device"], r["profile"], r["sensor"], r["axis"]) for r in shapes
                   if r["role"] == "configured") == Counter(
        (item.device, item.profile, sensor, axis)
        for item in catalog.offerings() for sensor in ("gyro", "accel") for axis in "XYZ"
    )
    for row in shapes:
        if row["first_minimum_s"]:
            assert float(row["first_tau_s"]) < float(row["first_minimum_s"]) < float(row["last_tau_s"])
            assert int(row["minimum_count"]) >= 1
        else:
            assert int(row["minimum_count"]) == 0
        ####
    ####
    assert {float(r["requested_s"]) for r in read(package, "replay")} == {7200, 86400}
####


def test_underprediction_inventory_uses_eligible_axes(package: ZipFile) -> None:
    profiles, axes = read(package, "underprediction"), read(package, "tail_axes")
    original = Counter((p["device"], p["profile"]) for p in read(package, "replay")
                       if p["role"] == "configured" and int(p["requested_s"]) == 7200
                       and p["figure_check"] == "underpredicts" and p["edge_sensitive"] != "True"
                       and p["provisional"] != "True")
    assert original and Counter((p["device"], p["profile"]) for p in profiles) == Counter(original.keys())
    assert Counter((p["device"], p["profile"], p["sensor"], p["axis"]) for p in axes) == Counter(
        (*key, sensor, axis) for key in original for sensor in ("gyro", "accel") for axis in "XYZ"
    )
    index = package.read("README.md").decode()
    for name in {r["document"] for r in profiles}:
        assert index.count(f"]({name})") == 1
    ####
    for row in profiles:
        key = row["device"], row["profile"]
        checks = [a for a in axes if (a["device"], a["profile"]) == key]
        assert int(row["original_low_axes"]) == original[key]
        assert int(row["late_rms_improved_axes"]) == sum(
            float(a["fit_late_rms"]) < float(a["original_late_rms"]) for a in checks
        )
        assert all(float(a["original_white_fit_bias_late_rms"]) < float(a["original_late_rms"]) for a in checks)
    ####
    for row in axes:
        assert float(row["white_ratio"]) == pytest.approx(float(row["fit_white_si"]) / float(row["original_white_si"]))
        if row["fit_2h"] == "PDF path boundary":
            assert row["boundary_check"] and row["path_at_7200s_over_fit"]
        ####
        if row["prefix_2h"] == "PDF path boundary":
            assert row["prefix_boundary_check"] and row["path_at_7200s_over_prefix"]
        ####
    ####
####


def test_paired_controls_preserve_additive_variances_and_domains(package: ZipFile) -> None:
    checks = {(r["device"], r["profile"], r["sensor"], r["axis"]): r for r in read(package, "tail_axes")}
    for r in read(package, "tail_points"):
        row = checks[r["device"], r["profile"], r["sensor"], r["axis"]]
        t = float(r["averaging_s"])
        inside = float(row["start_s"]) <= t <= float(row["end_s"])
        assert inside == bool(r["fit_deviation_si"]) == bool(r["fit_white_only_si"]) == bool(r["original_white_fit_bias_si"])
        if inside:
            w0, w1, trial, control = (float(r[k]) for k in (
                "configured_deviation_si", "fit_white_only_si", "fit_deviation_si", "original_white_fit_bias_si"
            ))
            assert w0**2 + trial**2 == pytest.approx(w1**2 + control**2, rel=1e-12, abs=0)
        ####
        assert bool(r["forecast_deviation_si"]) == (inside and t > float(row["prefix_cutoff_s"]))
        assert r["sha256"] == row["sha256"]
    ####
####


def test_replays_use_native_ensemble_statistics(package: ZipFile) -> None:
    sims = json.loads(package.read("tail_simulations.json"))
    fits = json.loads(package.read("tail_fits.json"))
    assert set(fits) == set(sims) == {r["device"] for r in read(package, "underprediction")}
    for row in read(package, "tail_axes"):
        panel = fits[row["device"]]["panels"][row["sensor"]]
        assert panel["sha256"] == row["sha256"]
        assert "prefix" in panel["axes"][row["axis"]]
    ####
    for channels in sims.values():
        for block in channels.values():
            expected = np.asarray(block["expected"])
            empirical = np.asarray(block["simulated"])
            relative = empirical / expected
            assert block["max_relative_error"] == pytest.approx(np.max(abs(relative - 1)))
            # Each statistic is quadratic in Gaussian innovations. Only paths are independent.
            assert np.max(abs(relative**2 - 1)) < 6 * np.sqrt(2 / block["runs"])
            assert block["grid_effect"] == pytest.approx(np.max(abs(expected / block["continuous_si"] - 1)))
            np.testing.assert_allclose(np.asarray(block["tau_s"]) * block["windows"], block["record_s"])
        ####
    ####
####


def test_readings_outside_a_fit_are_extrapolation_only(package: ZipFile) -> None:
    later = read(package, "later_readings")
    devices = {r["device"] for r in read(package, "underprediction")}
    assert Counter((r["device"], r["sensor"], r["axis"], float(r["averaging_s"])) for r in later) == Counter(
        (device, sensor, axis, h * 3600) for device in devices for sensor in ("gyro", "accel")
        for axis in "XYZ" for h in (4, 8, 12, 24)
    )
    assert any(r["in_fit_ratio"] for r in later) and any(r["extrapolation_ratio"] for r in later)
    for check in later:
        assert not check["physical_run_limit_s"]
        assert not (check["in_fit_ratio"] and check["extrapolation_ratio"])
        if check["in_fit_ratio"]:
            assert max(json.loads(check["neighbors_s"])) <= float(check["fit_end_s"])
        ####
    ####
####


def test_four_hour_challenge_uses_disjoint_intervals(package: ZipFile) -> None:
    four = json.loads(package.read("four_hour.json"))
    metrics = read(package, "four_hour")
    assert {(r["device"], r["sensor"], r["axis"]) for r in metrics} == {
        (device, sensor, axis) for device, item in four.items()
        for sensor, panel in item["panels"].items() for axis in panel["axes"]
    }
    assert any(item["document"] for item in four.values()) and any(not item["document"] for item in four.values())
    for device, item in four.items():
        assert item["physical_run_limit_s"] is None
        checks = [r for panel in item["panels"].values() for r in panel["axes"].values()]
        for row in checks:
            assert max(row["prefix"]["train_s"]) <= row["cutoff_s"] < min(row["withheld_s"])
            assert row["cutoff_s"] < 14400 <= row["last_s"]
            forecast = np.asarray(row["earlier_deviation_si"])
            errors = np.log10(np.array(row["observed_si"]) / forecast)
            assert np.abs(errors).max() == pytest.approx(row["withheld_peak"])
        ####
        eligible = (len(checks) == 6 and all(not r["full_failures"] and r["withheld_peak"] <= LOG_TOLERANCE
                                            for r in checks) and any(r["previous_peak"] > LOG_TOLERANCE for r in checks))
        assert bool(item["document"]) == eligible
        if not eligible:
            assert "simulation" not in item
            continue
        ####
        assert sha256(package.read(item["document"])).hexdigest() == item["document_sha256"]
        revised = load_profile_document_stream(BytesIO(package.read(item["document"])))
        prior = load_profile_document_stream(BytesIO(package.read(f"models/{device}.json")))
        assert not revised.metadata.active and revised.metadata.sources == prior.metadata.sources
        assert revised.sample_period_s == prior.sample_period_s
        for first, second in ((revised.config.accelerometer, prior.config.accelerometer),
                              (revised.config.gyroscope, prior.config.gyroscope)):
            assert first.noise_covariance == second.noise_covariance
        ####
        for sim in item["simulation"].values():
            assert sim["tau_s"][-1] == 14400
            assert np.max(abs((np.asarray(sim["simulated"]) / sim["expected"])**2 - 1)) < 6 * np.sqrt(2 / sim["runs"])
        ####
    ####
####


def test_honeywell_and_fit_documents_are_inactive_and_recoverable(package: ZipFile) -> None:
    grades = read(package, "honeywell")
    expected = {(o.device, o.profile) for o in catalog.offerings() if catalog[o.device].identity.vendor == "Honeywell"}
    assert Counter((r["device"], r["profile"]) for r in grades) == Counter(expected)
    guide_text = package.read("honeywell.md").decode()
    for row in read(package, "underprediction") + grades:
        assert not row["physical_run_limit_s"]
        if not row["document"]:
            assert row["profile"] == "random_walk"
            continue
        ####
        raw = package.read(row["document"])
        assert sha256(raw).hexdigest() == row["document_sha256"]
        doc = load_profile_document_stream(BytesIO(raw))
        assert not doc.metadata.active
        if row.get("role"):
            assert f"]({row['document']})" in guide_text
            guide = model_guide(row["device"], row["profile"])
            assert guide.extended and guide.extended.config == doc.config
        ####
    ####
    hg = next(r for r in grades if r["device"] == "hg9900" and r["profile"] == "nominal")
    assert hg["other_source"] in guide_text and hg["other_sha256"] != hg["input_sha256"]
    assert (float(hg["other_gyro_time_s"]), float(hg["other_accel_time_s"])) == (600, 1200)
####


def test_honeywell_integrals_and_averages_use_their_own_units(package: ZipFile) -> None:
    axes = read(package, "honeywell_axes")
    assert Counter((r["device"], r["profile"], int(r["requested_s"]), r["sensor"], r["axis"]) for r in axes) == Counter(
        (p["device"], p["profile"], t, sensor, axis) for p in read(package, "honeywell")
        for t in (7200, 86400) for sensor in ("gyro", "accel") for axis in "XYZ"
    )
    for row in axes:
        if not row["role"]:
            assert not row["extended_allan_deviation"] and not row["drive_si_per_sqrt_s"]
            continue
        ####
        for metric, quantity in (("allan_ratio", "allan_deviation"), ("integral_ratio", "integral_sigma")):
            assert float(row[metric]) == pytest.approx(float(row["extended_"+quantity]) / float(row["selected_"+quantity]))
        ####
        if row["device"] == "hg1700ag58" and int(row["requested_s"]) == 7200:
            assert float(row["allan_ratio"]) < 1 < float(row["integral_ratio"])
        ####
        if row["device"] == "hg9900":
            for metric in ("allan", "integral"):
                theory = float(row["other_" + ("allan_deviation" if metric == "allan" else "integral_sigma")])
                sampled = float(row["other_" + metric + "_ensemble_rms"])
                assert abs((sampled / theory)**2 - 1) < 6 * np.sqrt(2 / int(row["runs"]))
            ####
        ####
    ####
####


def test_secondary_studies_cannot_qualify_elapsed_time(package: ZipFile) -> None:
    other = read(package, "secondary")
    assert other and not any(r["physical_run_limit_s"] for r in other)
    for r in other:
        if r["role"] == "board":
            assert int(r["model_high_samples"]) + int(r["model_low_samples"]) > 0
        ####
        if r["study"] == "Hou (2004)" and r["role"] == "extended":
            assert (r["uses_study_context"] == "True") == (r["sensor"] == "accel")
        ####
    ####
####
