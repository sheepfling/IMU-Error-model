"""Source-scale simulation checks and frozen calibration of the CMU board."""

import numpy as np
import pytest

from examples.catalog.replay import ensemble, reconcile
from examples.catalog_explorer import figure_review
from research.allan.models.reviewed import review_file
from imu_error_model import AxisConfig, ImuConfig
from imu_catalog import catalog
from imu_catalog.qualification import figure_comparison
from imu_catalog.qualification.analytical import prediction
from research.allan.models.board_fit import DEVICE, build


def test_board_comparison_is_reproducible_and_separate():
    board = review_file("board_fit.json")
    rebuilt = build()
    assert board["source_sha256"] == rebuilt["source_sha256"]
    row = next(r for r in catalog.offerings() if r.device == DEVICE and r.profile == "nominal")
    sources = figure_review(row)
    profile = catalog[DEVICE].resolve("nominal")
    fit = ImuConfig.model_validate(board["config"])
    assert profile.sample_period_s == 0.005 and board["sample_period_s"] == 0.01
    assert profile.config.gyroscope.bias_random_walk_density == 0
    for field in ("gyroscope", "accelerometer"):
        for term in ("flicker_bias_std", "bias_random_walk_density"):
            np.testing.assert_allclose(getattr(getattr(fit, field), term), rebuilt["config"][field][term], rtol=1e-5)
        ####
    ####
    key = DEVICE + "/nominal"
    with pytest.raises(ValueError, match="same study"):
        reconcile(sources, profile.config, 0.005, key, 0, dict(board, source_sha256="wrong"))
    ####
    reconcile(sources, profile.config, 0.005, key, 0, board)
    for sensor, source in sources.items():
        for axis, trace in source["traces"].items():
            tau = np.array(trace["tau_s"])
            fitted = np.array(trace["board_deviation"])
            np.testing.assert_allclose(fitted**2, sum(np.array(v) for v in trace["board_variances"].values()))
            screen = board["panels"][sensor][axis]
            assert screen["calibration_s"][1] <= board["record_s"] / 10 < tau[-1]
            mask = (tau >= 1) & (tau <= board["record_s"] / 10)
            error = np.log10(fitted / trace["deviation"])[mask]
            choice = screen["candidates"]["FR"]
            assert np.sqrt(np.mean(error**2)) == pytest.approx(choice["calibration"]["log10_rms"])
            assert choice["calibration"]["log10_rms"] < 0.1 < 0.15 < choice["withheld"]["log10_rms"]
        ####
    ####
    trace = sources["gyro"]["traces"]["X"]
    panel = figure_comparison(DEVICE, sensor="gyro")
    assert panel
    source = panel.axes["X"]
    # The final digitized mark lies beyond the duration needed for two complete windows.
    usable = [i for i, t in enumerate(source.tau_s) if source.at(t).usable_for_record(board["record_s"])]
    last = usable[-1]
    assert source.tau_s[last] <= board["record_s"] / 2 < source.tau_s[-1]
    np.testing.assert_allclose(trace["agreement"]["configured_deviation"], np.degrees(source.predicted_si))
    trial = prediction(fit, "gyro", "X", source.tau_s)
    np.testing.assert_allclose(trace["board_deviation"], np.degrees(trial))
    assert abs(np.log(trial[last] / source.observed_si[last])) < abs(
        np.log(source.predicted_si[last] / source.observed_si[last])
    )
####


def test_block_paths_reach_end_without_inventing_readings():
    fitted = ImuConfig.model_validate(review_file("board_fit.json")["config"])
    source = figure_comparison(DEVICE, sensor="gyro")
    assert source
    times = [0.01, 10, 86400, *source.axes["X"].tau_s[-2:]]
    args = (fitted.gyroscope, 0.01, times, 512, 42, 180 / np.pi)
    sim = ensemble(*args)
    assert sim == ensemble(*args)
    np.testing.assert_array_equal(sim["factors"], np.rint(np.array(times) / args[1]))
    np.testing.assert_allclose(sim["tau_s"], times, atol=0.005)
    np.testing.assert_allclose(sim["record_s"], np.array(sim["tau_s"]) * 16)
    np.testing.assert_allclose(sim["simulated"], sim["expected"], rtol=0.09)
    with pytest.raises(ValueError, match="128"):
        ensemble(AxisConfig(), 0.1, times, 1, 42, 1)
    ####
####
