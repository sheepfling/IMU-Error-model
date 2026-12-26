"""Independent checks of the long-term figure comparison."""

import numpy as np
import pytest

from examples.catalog_explorer import figure_studies
from examples.catalog.allan import ensemble
from imu_error_model import ImuConfig
from research.allan.models.growth import components, flicker, solve


def test_synthetic_positive_walk_recovery() -> None:
    pytest.importorskip("scipy")
    t = np.geomspace(0.02, 3200.0, 41)
    w = np.array([2.0, 3.0, 4.0])[:, None] ** 2 / t
    y = np.sqrt(w + 1.7**2 * flicker(t) + 0.05**2 * t / 3)
    train = np.arange(len(t)) % 2 == 0
    fit = solve(t, w, y, train, "FR")
    assert fit["amplitudes"] == pytest.approx({"F": 1.7, "R": 0.05}, rel=1e-5)
    changed = y.copy()
    changed[:, ~train] *= 5.0
    assert solve(t, w, changed, train, "FR")["amplitudes"] == fit["amplitudes"]
    assert solve(t, w, np.sqrt(w), train, "W")["test"] == 0.0
####




def test_growth_studies() -> None:
    studies = figure_studies()
    for study in studies.values():
        run = study["growth"]
        for sensor, trial in run["fits"].items():
            original = study["fits"][sensor]
            tau = trial["tau_s"]
            assert tau == original["figure"]["tau_s"]
            assert tau[0] <= min(trial["simulation_tau_s"]) < max(trial["simulation_tau_s"]) <= tau[-1]
            predicted = sum(np.square(v) for v in trial["candidate_terms"].values())
            np.testing.assert_allclose(predicted, np.square(trial["candidate"]))
            np.testing.assert_allclose(trial["baseline_test"], original["baseline_error"])
            assert trial["simulation_vs_prediction"] < 0.06
            assert trial["stationary_simulation"]["simulation_vs_prediction"] < 0.06
            assert trial["stationary_simulation"]["simulation_tau_s"] == trial["simulation_tau_s"]
            assert (np.diff(trial["simulation_quantiles"], axis=1) >= 0).all()
            for deviation, variance in original["growth_curves"].values():
                np.testing.assert_allclose(np.square(deviation), variance)
            ####
            if trial["screen"]:
                assert trial["models"]["FR"]["tail"] <= 0.15
                assert trial["models"]["FR"]["test"] < 0.8 * trial["models"]["F"]["test"]
            ####
        ####
    ####
    assert not studies["sbg_pulse_40_v2"]["growth"]["fits"]["gyro"]["screen"]
####




def test_adis16470_tail(tmp_path) -> None:
    study = figure_studies()["ADIS16470"]
    growth = study["growth"]
    trial = growth["fits"]["gyro"]
    assert trial["screen"]
    assert set(trial["baseline_terms"]) == {"W", "G", "F"}
    assert set(trial["candidate_terms"]) == {"W", "R", "F"}
    assert trial["candidate"][0][-1] == pytest.approx(11.12, abs=0.05)
    assert trial["stationary_alternative"][0][-1] == pytest.approx(11.08, abs=0.05)
    config = ImuConfig.model_validate(growth["config"])
    axis = config.gyroscope
    assert axis.bias_correlation_time is None and axis.bias_std
    assert isinstance(axis.bias_std, float)
    sim = ensemble(config, growth["sample_period_s"], growth["seed"], tmp_path)
    inside = np.isin(sim.tau, trial["simulation_tau_s"])
    np.testing.assert_allclose(np.array(sim.deviation["Gyro X"])[:, inside] * 3600, trial["simulation_quantiles"][0])
    t = np.asarray(trial["tau_s"])
    np.testing.assert_allclose(
        components(axis, t)["R"], np.broadcast_to(float(axis.bias_std) ** 2 * t / 3, (3, len(t)))
    )
####
