"""Source alignment, statistical interpretation and held-out identification."""

import numpy as np
import pytest

from examples.catalog.cases import scores
from examples.catalog_explorer import figure_review
from imu_error_model import AxisConfig
from imu_catalog import catalog
from imu_catalog.qualification import AxisTrace, model_guide
from research.allan.models.agreement import identify, simulate, weights


def test_legacy_pulse_and_printed_variance():
    for device in ("sbg_pulse_40", "bmi088"):
        row = next(r for r in catalog.offerings() if r.device == device and r.profile == "nominal")
        panel = figure_review(row)["gyro"]
        trace = next(iter(panel["traces"].values()))
        data = trace["agreement"]
        ratio = np.asarray(data["configured_deviation"]) / trace["deviation"]
        np.testing.assert_allclose(ratio, data["predicted_over_reading"])
        if device == "sbg_pulse_40":
            assert panel["provisional"]
            assert data["usable_indices"] == []
            assert 1 / ratio[-1] == pytest.approx(2.87, abs=0.001)
            startup = catalog[device].resolve().config.gyroscope.turn_on_bias_std
            assert np.degrees(startup) * 3600 == pytest.approx(250)
        else:
            assert trace["printed_statistic"] == "variance"
            np.testing.assert_allclose(np.square(trace["deviation"]), trace["variance"])
            assert data["usable_indices"] == list(range(len(trace["tau_s"])))
        ####
    ####
####


@pytest.mark.parametrize("device", ["icm_20948", "ADIS16477-1"])
def test_plotted_extremes_exclude_short_records_and_uncertain_edges(device: str) -> None:
    row = next(r for r in catalog[device].offerings if r.profile == "nominal")
    trace = figure_review(row)["gyro"]["traces"]["X"]
    agreement = trace["agreement"]
    times = trace["tau_s"]
    usable = agreement["usable_indices"]
    assert times[usable[-1]] == model_guide(device).agreement("gyro")["X"].last_s
    assert usable[-1] < len(times) - 1
    if device == "icm_20948":
        assert len(times) == 95 and len(usable) == 94
        assert 2 * times[-2] < 66 * 3600 < 2 * times[-1]
        assert 1 / agreement["predicted_over_reading"][usable[-1]] == pytest.approx(762.9, rel=.001)
    ####
####


def test_region_gaps_and_weighting():
    t = np.array([0.1, 0.2, 100.0, 1000.0])
    trace = AxisTrace(tuple(t), (1.0,) * 4, (1.0,) * 4)
    assert not trace.at(10.).usable_for_record(None)
    assert trace.at(.15).usable_for_record(.4)
    assert not trace.at(.15).usable_for_record(.39)
    assert scores(t, np.array([2.0, 0.5, 1.0, 1.0]))["regions"]["1_to_100s"] is None
    np.testing.assert_allclose(weights(trace, 1000.0), [0.5, 0.5, 1.0, 0.1])
####


def test_recover_walk_and_check_block_estimator():
    pytest.importorskip("scipy")
    t = np.geomspace(0.1, 2000, 35)
    white = 1 / t
    y = np.sqrt(white + 0.05**2 * t / 3)
    trace = AxisTrace(tuple(t), tuple(y), tuple(np.sqrt(white)), 0.01)
    study = identify(trace, white[None, :], None, 0.001, 37)
    assert study["exploratory_choice"] == "R"
    assert study["candidates"]["R"]["amplitudes_si"]["R"] == pytest.approx(0.05)
    # Each estimate pools 6144 independent Gaussian differences (relative SD about 0.9%).
    assert study["simulation"] and max(abs(v["ratio"] - 1) for v in study["simulation"]) < 0.05
    cfg = AxisConfig.model_validate(study["isolated_config"])
    grid = t[np.linspace(0, len(t) - 1, 9).astype(int)]
    assert simulate(cfg, grid, 0.001, 37) == study["simulation"]
####
