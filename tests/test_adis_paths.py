"""Regression checks for the separate 25 °C path models."""

from pathlib import Path

import numpy as np
import pytest

from research.allan.models.reviewed import review_file
from imu_error_model import load_profile_document
from imu_catalog import catalog
from imu_catalog.qualification import figure_comparison
from imu_catalog.qualification.analytical import prediction
from imu_catalog.qualification.comparison import LOG_TOLERANCE
from research.allan.models.adis_paths import LIMITS, PathData, candidate, evaluate, export, samples
from research.allan.capture.figure_paths import verify_paths


def test_path_models_stay_with_the_source_and_do_not_replace_the_chip(tmp_path: Path) -> None:
    records = review_file("adis_paths_fit.json")
    assert set(records) == set(LIMITS)
    assert {k for k, v in records.items() if not v["path_passes"]} == {"ADIS16477-1"}
    assert records["ADIS16477-1"]["document"] is None
    assert records["ADIS16477-1"]["panels"]["gyro"]["axes"]["X"]["failures"] == ["path residual"]
    assert records["ADIS16470"]["independent"]["runs_X"]["median_rms"] > LOG_TOLERANCE
    for device, record in records.items():
        for sensor, panel in record["panels"].items():
            figure = figure_comparison(device, sensor=sensor)
            assert figure and panel["sha256"] == figure.source_sha256
            assert panel["axes"].keys() == figure.axes.keys()
            for x in panel["axes"].values():
                assert x["late_rms"] < x["nominal_late_rms"]
                if record["path_passes"]:
                    assert x["max_error"] <= LOG_TOLERANCE
                ####
            ####
        ####
    ####
    export({"ADIS16475-1": records["ADIS16475-1"]}, tmp_path)
    fitted = load_profile_document(tmp_path / "ADIS16475-1.json")
    base = catalog["ADIS16475-1"].resolve()
    assert not fitted.metadata.active and fitted.metadata.sources == base.metadata.sources
    assert fitted.sample_period_s == base.sample_period_s
    assert base.config.gyroscope.bias_random_walk_density == 0
    assert fitted.config.gyroscope.bias_correlation_time is not None
    assert isinstance(fitted.config.gyroscope.bias_random_walk_density, tuple)
    assert fitted.config.gyroscope.bias_random_walk_density[0] == 0
    assert fitted.config.gyroscope.bias_random_walk_density[1] > 0
    assert records["ADIS16475-1"]["panels"]["accel"]["axes"]["Z"]["withheld_rms"] > LOG_TOLERANCE
####


def test_adis16475_gyro_fitting_and_blocked_prediction() -> None:
    device = "ADIS16475-1"
    panel, = [p for p in verify_paths() if p.sensor == "gyro" and device in p.devices]
    data = {a: samples(panel, a, device) for a in panel.strokes}
    config, scores = evaluate(catalog[device].resolve().config.gyroscope, data, 7200)
    reviewed = review_file("adis_paths_fit.json")[device]["panels"]["gyro"]["axes"]
    for a, score in scores.items():
        assert score.code == reviewed[a]["code"]
        saved = reviewed[a]
        np.testing.assert_allclose(
            [score.max_error, score.withheld_rms, score.endpoint_ratio],
            [saved["max_error"], saved["withheld_rms"], saved["endpoint_ratio"]], rtol=1e-4,
        )
    ####
    assert config.bias_correlation_time is not None
    assert not any(data["X"].training(1800) & (data["X"].tau >= 1800))
    base = catalog[device].resolve().config
    assert prediction(base, "gyro", "X", (7200.,))[0] < 0.06 * scores["X"].endpoint_si
    assert 0.90 < scores["X"].endpoint_ratio < 1
####


def test_kernel_calibration_keeps_white_and_holdout_separate() -> None:
    tau = np.geomspace(1, 1000, 18)
    mask = tau < 300
    white, walk = 0.002, 0.00015
    observed = np.sqrt(white**2 / tau + walk**2 * tau / 3)
    observed[~mask] *= 100
    path = PathData(tau, observed, white, 0.0, float(tau[-1]))
    fitted = candidate(path, mask, {"R": tau[mask] / 3})
    assert fitted.amplitudes_si["R"] == pytest.approx(walk, rel=1e-3)
    assert fitted.train_l4 < 1e-3
    for invalid in ({"N": 1 / tau[mask]}, {"R": tau / 3}, {"R": -tau[mask]}, {"F": np.zeros(mask.sum())}):
        with pytest.raises(ValueError):
            candidate(path, mask, invalid)
        ####
    ####
####
