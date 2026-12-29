"""Protect the scientific contract at the boundary of the three fit archives."""

from copy import deepcopy
from pathlib import Path

import numpy as np
from pydantic import ValidationError
import pytest

from imu_catalog.qualification import figure_comparison
from research.allan.models import reviewed
from research.allan.models.reviewed import FitLibrary, FitStudy, WindowAxis, library, review_file
from research.allan.models.solver import solve


def test_source_formats_resolve_scope_without_filling_missing_axes() -> None:
    fits = library()
    original = review_file("adis_paths_fit.json")["ADIS16470"]
    unnamed = fits.manufacturer["ADIS16470"]
    assert set(unnamed.panels["gyro"].axes) == {"unspecified"}
    assert unnamed.interval("gyro", "unspecified") == tuple(original["interval_s"])

    window = fits.windows["ADIS16500"]
    assert window.common_intervals()["gyro"] == window.panels["gyro"].interval_s
    assert fits.windows["bmi088"].document is None
    trial = fits.windows["bmi088"].peak_trial
    assert trial and trial.document and not trial.document.metadata.active

    sparse = fits.sparse.pulse["sbg_pulse_20"]
    raw = review_file("sparse_figures.json")["pulse"]["sbg_pulse_20"]["panels"]
    for sensor, panel in sparse.panels.items():
        bounds = []
        for axis, fit in panel.axes.items():
            recorded = raw[sensor]["axes"][axis]
            bounds.append(recorded["interval_s"])
            assert sparse.interval(sensor, axis) == tuple(recorded["interval_s"])
            channel = panel.prefix_channel(axis)
            assert channel.white_noise_density == recorded["fixed_white_si"]
            assert channel.bias_random_walk_density == fit.prefix.amplitudes_si.get("R", 0.)
            if "G" not in fit.prefix.amplitudes_si:
                assert channel.bias_correlation_time is None
            ####
        ####
        assert sparse.common_intervals()[sensor] == (max(a for a, _ in bounds), min(b for _, b in bounds))
    ####
####


@pytest.mark.parametrize("case", [
    "missing_axis", "unknown_axis", "missing_channel", "backwards", "future_training",
    "duplicate_white", "negative_amplitude", "unmodeled_term", "missing_correlation", "undocumented_field",
    "active_profile", "missing_document", "unreviewed_run", "rejected_path", "invalid_digest",
])
def test_malformed_review_fails_before_use(case: str) -> None:
    data = review_file("sparse_figures.json")["pulse"]["sbg_pulse_20"]
    panel = data["panels"]["gyro"]
    trace = panel["axes"]["X"]
    match case:
        case "missing_axis":
            del panel["axes"]["Z"]
        case "unknown_axis":
            panel["axes"]["unspecified"] = deepcopy(trace)
        case "missing_channel":
            del data["panels"]["accel"]
        case "backwards":
            trace["interval_s"].reverse()
        case "future_training":
            panel["cutoff_s"] = trace["interval_s"][-1]
        case "duplicate_white":
            trace["white_si"] = 2 * trace["fixed_white_si"]
        case "negative_amplitude":
            trace["prefix"]["amplitudes_si"]["F"] = -1
        case "unmodeled_term":
            trace["prefix"]["amplitudes_si"]["drift"] = 1
        case "missing_correlation":
            assert trace["prefix"]["amplitudes_si"]["G"] > 0
            del panel["prefix_correlation_s"]
        case "undocumented_field":
            trace["amplitude"] = 1
        case "active_profile":
            data["document"]["metadata"]["active"] = True
        case "missing_document":
            data["document"] = None
        case "unreviewed_run":
            data["physical_run_limit_s"] = 7200.
        case "rejected_path":
            data["passed"] = False
        case "invalid_digest":
            panel["sha256"] = "unverified"
        case _:
            raise AssertionError(case)
    ####
    with pytest.raises(ValidationError):
        FitStudy.model_validate(data)
    ####
####


def test_sparse_fit_rejects_missing_reading_even_when_endpoints_match() -> None:
    study = library().sparse.pulse["sbg_pulse_20"]
    figure = figure_comparison("sbg_pulse_20", sensor="gyro")
    assert figure is not None
    times = study.reading_times("gyro", "X", figure.axes["X"].tau_s)
    assert len(times) > 2
    assert (times[0], times[-1]) == study.interval("gyro", "X")
    with pytest.raises(ValueError):
        study.reading_times("gyro", "X", times[:1] + times[2:])
    ####
####


def test_fit_publication_preserves_source_fields_and_isolates_mutable_views() -> None:
    fits = library()
    separate = library()
    trial = separate.windows["bmi088"].peak_trial
    assert trial
    for device, study, raw in (
        ("ADIS16470", separate.manufacturer["ADIS16470"], review_file("adis_paths_fit.json")["ADIS16470"]),
        ("bmi088", trial, review_file("long_window.json")["bmi088"]["peak_trial"]),
        ("sbg_pulse_80", separate.sparse.pulse["sbg_pulse_80"], review_file("sparse_figures.json")["pulse"]["sbg_pulse_80"]),
    ):
        original = fits.export(device, study)
        assert original == raw
        assert FitStudy.model_validate(original) == study
        original.clear()
        assert fits.export(device, study) == raw
    ####
    with pytest.raises(ValueError):
        fits.export("bmi088", separate.manufacturer["ADIS16470"])
    ####
    separate.windows["bmi088"].panels.clear()
    assert fits.windows["bmi088"].panels == library().windows["bmi088"].panels
####


def test_verified_cache_cannot_hide_changed_archive(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    library()
    archive = tmp_path / "research" / "allan" / "reviewed" / "adis_paths_fit.json"
    archive.parent.mkdir(parents=True)
    archive.write_text("{}")
    monkeypatch.setattr(reviewed, "ROOT", tmp_path / "research")
    with pytest.raises(ValueError, match="Stale review"):
        library()
    ####
####


def test_board_window_retains_unscored_neighbor_coordinates() -> None:
    fits = library()
    panel = fits.windows["bmi088"].panels["gyro"]
    trace = panel.axes["X"]
    assert isinstance(trace, WindowAxis)
    assert trace.neighbor_s[0] < 7200 < trace.neighbor_s[-1]
    assert panel.interval_s and panel.interval_s[1] < 7200
    assert not trace.observed_over_fit and not trace.observed_over_prefix
    raw = review_file("long_window.json")["bmi088"]
    invalid = raw["panels"]["gyro"]["axes"]["X"]
    invalid.update(two_hour="close", observed_over_fit=[1.0, 1.0])
    with pytest.raises(ValidationError):
        FitStudy.model_validate(raw)
    ####
####


@pytest.mark.parametrize("missing", ["endpoint_si", "endpoint_ratio", "interleaved_rms", "code", "amplitudes_si"])
def test_path_rejects_partial_fit_and_endpoint_records(missing: str) -> None:
    raw = review_file("adis_paths_fit.json")["ADIS16475-1"]
    del raw["panels"]["gyro"]["axes"]["X"][missing]
    with pytest.raises(ValidationError):
        FitStudy.model_validate(raw)
    ####
####


def test_family_fit_cannot_silently_borrow_a_grade_coefficient() -> None:
    sparse = review_file("sparse_figures.json")
    family = next(iter(sparse["honeywell"].values()))
    axis = family["panels"]["gyro"]["axes"]["X"]
    assert axis["fixed_white_si"] is None
    assert axis["selected"]["amplitudes_si"].pop("N") > 0
    with pytest.raises(ValidationError):
        FitLibrary.model_validate({"manufacturer": {}, "windows": {}, "sparse": sparse})
    ####
####


def test_pooled_times_retain_trace_order_and_distinct_white_inputs() -> None:
    pytest.importorskip("scipy")
    t = np.array([1., 1.2, 1., 30., 27., 35., 600., 600.])
    variance = (np.linspace(.1, .3, len(t))**2 / t)[None, :]
    observed = np.sqrt(variance + .03**2 * t / 3)
    training = t < 600.
    result = solve(t, variance, observed, training, "R")
    assert result.amplitudes["R"] == pytest.approx(.03, rel=1e-5)
    np.testing.assert_allclose(result.prediction, observed, rtol=1e-5, atol=0.)
    assert result.test is not None and result.test < 1e-5
    assert not result.edge and result.time is None
####


@pytest.mark.parametrize("case", [
    "empty_mask", "integer_mask", "zero_time", "nan_reading", "negative_variance",
    "mismatched_axes", "negative_weight", "zero_weights", "duplicate_process", "unknown_process",
])
def test_fit_inputs_rejected_before_optimization(case: str) -> None:
    pytest.importorskip("scipy")
    t = np.geomspace(.1, 10, 9)
    variance = (1 / t)[None, :]
    observed = np.sqrt(variance)
    mask = t <= 1
    weights = np.ones_like(t)
    code = "F"
    match case:
        case "empty_mask":
            mask[:] = False
        case "integer_mask":
            mask = mask.astype(int)
        case "zero_time":
            t[0] = 0
        case "nan_reading":
            observed[0, 0] = np.nan
        case "negative_variance":
            variance[0, 0] = -1
        case "mismatched_axes":
            observed = np.vstack([observed, observed])
        case "negative_weight":
            weights[0] = -1
        case "zero_weights":
            weights[mask] = 0
        case "duplicate_process":
            code = "FF"
        case "unknown_process":
            code = "Z"
        case _:
            raise AssertionError(case)
    ####
    with pytest.raises(ValueError):
        solve(t, variance, observed, mask, code, weights=weights)
    ####
####
