"""Source-bounded fits must not replace the nominal IMU or imply an elapsed-time qualification."""

from collections import Counter

import numpy as np

from research.allan.models.reviewed import FitStudy
import pytest

from research.allan.models.reviewed import review_file
from imu_error_model import AxisConfig
from imu_catalog import catalog
from imu_error_model.config import ProfileDocument
from imu_catalog.qualification import figure_comparison
from imu_catalog.qualification.analytical import prediction
from imu_catalog.qualification.comparison import LOG_TOLERANCE
from research.allan.models.long_window import ADIS, BOARDS, FIELDS, RECHECK, SLOW, build, simulations
from research.allan.models.sparse_figures import SparseData
from research.allan.validation.family_transfer import white_floor


def test_figure_replay_and_two_hour_forecast() -> None:
    saved = review_file("long_window.json")
    replay = build()
    assert set(saved) == set(replay) == set(ADIS + BOARDS + RECHECK)
    for device, result in replay.items():
        assert result["physical_run_limit_s"] is None
        assert result["path_passes"] == saved[device]["path_passes"] == (device in ADIS)
        if device in BOARDS + RECHECK:
            trial = result["peak_trial"]
            assert trial["path_passes"] and not trial["document"]["metadata"]["active"]
            for sensor, panel in trial["panels"].items():
                source = figure_comparison(device, sensor=sensor)
                assert source and panel["sha256"] == source.source_sha256
                for label, axis in panel["axes"].items():
                    saved_axis = saved[device]["peak_trial"]["panels"][sensor]["axes"][label]
                    assert axis["code"] == saved_axis["code"]
                    assert axis["interleaved_max"] <= LOG_TOLERANCE
                    assert axis["checked_points"] == axis["interleaved_points"] + len(axis["train_s"])
                    assert axis["interleaved_points"] > 0
                    assert not set(axis["train_s"]).intersection(source.axes[label].supplemental_s)
                    assert axis["max_error"] == pytest.approx(saved_axis["max_error"], abs=1e-6)
                    assert max(axis["prefix"]["train_s"]) <= panel["cutoff_s"] < min(axis["withheld_s"])
                ####
            ####
        ####
        for sensor in ("gyro", "accel"):
            panel = result["panels"][sensor]
            source = figure_comparison(device, sensor=sensor)
            assert source and panel["sha256"] == source.source_sha256
            for a, check in panel["axes"].items():
                original = saved[device]["panels"][sensor]["axes"][a]
                for k in ("code", "two_hour", "prefix_two_hour", "failures"):
                    assert check[k] == original[k]
                ####
                # Reconstructed log-axis times can differ by a few ulps across libm builds.
                np.testing.assert_array_max_ulp(check["train_s"], original["train_s"], maxulp=4)
                for k in ("max_error", "withheld_rms", "late_rms"):
                    assert check[k] == pytest.approx(original[k], rel=1e-4)
                ####
                assert max(check["prefix"]["train_s"]) <= panel["cutoff_s"] < min(check["withheld_s"])
                assert not set(check["train_s"]).intersection(source.axes[a].supplemental_s)
                if check["two_hour"] == "close":
                    assert min(check["neighbor_s"]) > panel["cutoff_s"]
                    assert max(check["neighbor_s"]) <= panel["interval_s"][1]
                ####
            ####
        ####
    ####
####


def test_adis_documents_fit_only_visible_channels() -> None:
    review = review_file("long_window.json")
    for device in ADIS:
        result = review[device]
        base = catalog[device].resolve()
        doc = ProfileDocument.model_validate(result["document"])
        assert not doc.metadata.active and base.metadata.sources == doc.metadata.sources
        assert doc.sample_period_s == base.sample_period_s
        hits = Counter()
        for sensor, panel in result["panels"].items():
            field = FIELDS[sensor]
            assert getattr(doc, field).model_dump(exclude=set(SLOW)) == getattr(base.config, field).model_dump(
                exclude=set(SLOW)
            )
            for a, check in panel["axes"].items():
                assert check["max_error"] <= LOG_TOLERANCE
                hits[check["two_hour"]] += 1
                if check["two_hour"] == "close":
                    source = figure_comparison(device, sensor=sensor)
                    assert source
                    trace = source.axes[a]
                    times = tuple(check["neighbor_s"])
                    expected = prediction(doc, sensor, a, times)
                    observed = [trace.observed_si[trace.tau_s.index(t)] for t in times]
                    np.testing.assert_allclose(np.array(observed) / expected, check["observed_over_fit"])
                else:
                    assert panel["interval_s"][1] < 7200
                ####
            ####
        ####
        if device in {"ADIS16575-2", "ADIS16576-2", "ADIS16577-3"}:
            assert hits == {"close": 3, "case_limit": 3}
        else:
            assert hits == {"close": 6}
            missed = "Z" if device == "ADIS16577-2" else "Y"
            assert result["panels"]["gyro"]["axes"][missed]["prefix_two_hour"] == "underpredicts"
            if device.startswith("ADIS16505"):
                assert result["original_panels"]["accel"]["axes"]["Y"]["failures"] == ["late direction"]
                assert result["panels"]["accel"]["axes"]["Y"]["modeled_change"] > 0
            ####
        ####
    ####
    data = simulations({"ADIS16575-2": FitStudy.model_validate(review["ADIS16575-2"])})["ADIS16575-2"]
    assert 7200 in data["gyro"]["tau_s"] and max(data["accel"]["tau_s"]) < 2000
####


def test_board_tail_is_diagnostic_only() -> None:
    review = review_file("long_window.json")
    for d in BOARDS:
        assert review[d]["document"] is None
        for panel in review[d]["panels"].values():
            assert panel["interval_s"][1] <= panel["record_s"] / 10
        ####
    ####
    assert review["bmi088"]["panels"]["accel"]["axes"]["Z"]["failures"] == ["late direction"]
    y = review["icm_20948"]["panels"]["gyro"]["axes"]["Y"]
    assert y["outside_screen"]["24"]["status"] == "overpredicts"
    assert y["two_hour"] == "close" and y["failures"] == ["residual"]
####


def test_unknown_mounting_uses_least_white_variance() -> None:
    path = SparseData(np.array([1., 4.]), np.array([0.6, 0.5]), 0., .01, 4.)
    # The smallest diagonal is 2. The minimum over all orientations is 1.
    axis = AxisConfig(noise_covariance=((2., 1., 0.), (1., 2., 0.), (0., 0., 4.)))
    check = white_floor(axis, path)
    assert check["min_density_si"] == pytest.approx(1.)
    assert check["incompatible_samples"] == 1 and check["worst_s"] == 1.
####


def test_board_alternatives_keep_native_study_rate_and_do_not_qualify_chips() -> None:
    from imu_catalog.qualification import short_noise_case

    review = review_file("long_window.json")
    for device in BOARDS:
        trial = review[device]["peak_trial"]
        doc = ProfileDocument.model_validate(trial["document"])
        short = short_noise_case(device)
        assert short and doc.sample_period_s == short.document.sample_period_s == .01
        assert catalog[device].resolve().sample_period_s == .005
        assert not doc.metadata.active and "board_study" in doc.metadata.tags
        assert trial["physical_run_limit_s"] is None
        for sensor, panel in trial["panels"].items():
            assert panel["sha256"] == short.source_sha256
            field = FIELDS[sensor]
            assert getattr(doc, field).noise_covariance == getattr(short.document, field).noise_covariance
            for axis in panel["axes"].values():
                assert not axis["failures"] and axis["max_error"] <= LOG_TOLERANCE
                assert axis["two_hour"] == ("case_limit" if device == "bmi088" else "close")
                assert "R" not in axis["code"] or axis["rise_resolved"]
            ####
        ####
    ####
    assert review["icm_20948"]["peak_trial"]["panels"]["gyro"]["axes"]["Y"]["outside_screen"]["24"]["status"] == "overpredicts"
####


def test_restricted_fit_preserves_the_earlier_rejection() -> None:
    from examples.catalog.recommendations import recommendation
    name = "ADIS16477-1"
    assert recommendation(name) is None
    review = review_file("long_window.json")[name]
    assert review["document"] is None
    assert review["panels"]["gyro"]["axes"]["X"]["failures"] == ["residual"]
    trial = review["peak_trial"]
    doc = ProfileDocument.model_validate(trial["document"])
    assert not doc.metadata.active and trial["physical_run_limit_s"] is None
    for sensor, panel in trial["panels"].items():
        assert panel["interval_s"][0] == 1.
        field = FIELDS[sensor]
        assert getattr(doc, field).white_noise_density == getattr(catalog[name].resolve().config, field).white_noise_density
        assert all(x["training"] == "alternate vertices" for x in panel["axes"].values())
    ####
    gyro = trial["panels"]["gyro"]["axes"]
    assert gyro["X"]["two_hour"] == gyro["Y"]["two_hour"] == "borderline"
    assert gyro["X"]["prefix_two_hour"] == "overpredicts"
    assert gyro["Y"]["prefix_two_hour"] == "underpredicts"
####


def test_peak_solver_variances_and_prefix_isolation() -> None:
    from research.allan.models.peak import bounded, select
    from research.allan.models.growth import flicker

    t = np.geomspace(1, 1e4, 81)
    kernels = {"F": flicker(t), "R": t/3}
    y = np.sqrt(.001**2/t + .0001**2*kernels["F"] + .00001**2*kernels["R"])
    for scale in [1., 1e-6]:
        result = bounded(t, scale*y, scale*.001, kernels)
        assert result.train_peak < 1e-6
        assert result.amplitudes_si["F"] / scale == pytest.approx(.0001, rel=1e-5)
        assert result.amplitudes_si["R"] / scale == pytest.approx(.00001, rel=1e-5)
    ####
    paths = {a: SparseData(t, y, .001, .01, t[-1]) for a in "XYZ"}
    before = select(paths, 2500)
    y[t > 2500] *= 100
    assert before == select(paths, 2500)
####
