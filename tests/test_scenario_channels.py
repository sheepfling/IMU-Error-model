"""The scenario generator must carry the reviewed axes and replace only the intended error terms."""

from copy import deepcopy
import json
from math import expm1, hypot

import numpy as np
import pytest

from imu_error_model import AxisConfig
from imu_catalog import catalog
from imu_catalog.qualification import run_scenario
from research.allan.models.run_scenarios import AXIS_FITS, projection
from research.allan.models.scenario_channels import (
    AxisStudy, freeze, remove_reversion, select_study, with_dynamics,
)


def test_reviewed_axis_studies_reproduce_optional_configurations() -> None:
    """Every selected study must reconstruct its own saved scenario, independent of JSON key order."""
    decisions = json.loads(AXIS_FITS.read_bytes())
    accepted, rejected = set(), set()
    for device, raw in decisions.items():
        selected = select_study(raw)
        saved = run_scenario(device)
        if selected is None:
            rejected.add(device)
            assert saved is None or saved.kind not in {"axis_fit", "window_fit", "replay"}
            continue
        ####
        accepted.add(selected.kind)
        assert saved and saved.kind == selected.kind
        assert AxisStudy.model_validate_json(selected.model_dump_json()) == selected
        base = catalog[device].resolve().config
        for study, before, actual in (
            (selected.gyro, base.gyroscope, saved.config.gyroscope),
            (selected.accel, base.accelerometer, saved.config.accelerometer),
        ):
            assert study.apply(before) == actual
            if study.white is None:
                assert before.white_noise_density == actual.white_noise_density
                assert before.noise_covariance == actual.noise_covariance
            else:
                assert actual.white_noise_density == 0.0
                assert actual.noise_covariance is not None
                np.testing.assert_allclose(actual.noise_covariance, np.diag(np.square(study.white)), atol=0)
            ####
        ####
        for panel in raw["panels"].values():
            panel["axes"] = dict(reversed(panel["axes"].items()))
        ####
        assert select_study(raw) == selected
    ####
    assert rejected and accepted == {"axis_fit", "replay", "window_fit"}
####


@pytest.mark.parametrize("defect", [
    "axis", "channel", "interval", "missing_amplitude", "different_model", "negative", "missing_white",
    "nonfinite", "missing_decision", "text_boolean",
])
def test_incomplete_or_invalid_axis_decision_stops_at_intake(defect: str) -> None:
    # A small synthetic window allows each invariant to be changed independently.
    axis = {
        "first_s": 1.0, "last_s": 50.0, "model": "FR",
        "models": {"FR": {"amplitudes_si": {"F": 0.05, "R": 0.002}}},
    }
    levels = {"F": 0.05, "R": 0.002}
    fit: dict[str, object] = dict(axis, models={"FR": {"amplitudes_si": levels}}, white_si=0.01)
    axes = {key: dict(axis, window=fit if key == "Y" else deepcopy(fit)) for key in "XYZ"}
    panel = {
        "source": "https://example.org/figure", "title": "Synthetic test",
        "axes": axes,
    }
    panels = {"gyro": panel, "accel": deepcopy(panel)}
    raw: dict[str, object] = dict(
        panels=panels,
        passes=False, reading_sensitive=False, band_checks={"test": {"passes": True}},
        window_passes=True, window_sensitive=False,
    )
    assert select_study(raw) is not None
    match defect:
        case "axis":
            axes["unknown"] = axes.pop("X")
        case "channel":
            del panels["accel"]
        case "interval":
            fit["first_s"], fit["last_s"] = 100.0, 200.0
        case "missing_amplitude":
            del levels["R"]
        case "different_model":
            fit["model"] = "F"
        case "negative":
            levels["F"] = -1.0
        case "missing_white":
            del fit["white_si"]
        case "nonfinite":
            fit["white_si"] = float("nan")
        case "missing_decision":
            del raw["window_sensitive"]
        case "text_boolean":
            raw["window_passes"] = "false"
        case _:
            raise AssertionError(defect)
    ####
    with pytest.raises(ValueError):
        select_study(raw)
    ####
####


def test_replacing_fitted_terms_preserves_other_channel_properties() -> None:
    base = AxisConfig(
        white_noise_density=0.02, turn_on_bias_std=0.3, bias_std=0.4, bias_correlation_time=20,
        measurement_range=5.0, scale_factor=0.001, quantization_step=0.005, output_scale=0.5,
    )
    modified = with_dynamics(base, walk=0.02, flicker=(0.02, 0.01, 0.05))
    assert modified.bias_std == base.bias_std
    assert modified.bias_correlation_time == base.bias_correlation_time
    assert modified.bias_random_walk_density == 0.02
    assert base.bias_random_walk_density == base.flicker_bias_std == 0.0
    # Checking the full reconstructed channel also catches accidental changes to calibration or electronics.
    assert modified == AxisConfig(
        white_noise_density=0.02, turn_on_bias_std=0.3, bias_std=0.4, bias_correlation_time=20,
        measurement_range=5.0, scale_factor=0.001, quantization_step=0.005, output_scale=0.5,
        bias_random_walk_density=0.02, flicker_bias_std=(0.02, 0.01, 0.05),
        flicker_min_correlation_time=1.0, flicker_max_correlation_time=10000.0, flicker_components=16,
    )
####


def test_incompatible_drives_and_invalid_scales_are_rejected_before_copy() -> None:
    legacy_walk = AxisConfig(bias_std=0.05)
    with pytest.raises(ValueError):
        with_dynamics(legacy_walk, walk=0.02)
    ####
    with pytest.raises(ValueError):
        with_dynamics(AxisConfig(), stationary=0.1)
    ####
    with pytest.raises(ValueError):
        with_dynamics(AxisConfig(), correlation_s=30)
    ####
    with pytest.raises(ValueError):
        with_dynamics(AxisConfig(), white=(0.1, -0.1, 0.1))
    ####
    with pytest.raises(ValueError):
        with_dynamics(AxisConfig(), walk=float("nan"))
    ####
####


@pytest.mark.parametrize("dt", [0.0005, 0.005, 0.1])
def test_releasing_mean_reversion_preserves_one_step_variance(dt: float) -> None:
    start, sigma, correlation = 0.08, 0.05, 300.0
    base = AxisConfig(turn_on_bias_std=start, bias_std=sigma, bias_correlation_time=correlation)
    fixed, released = freeze(base), remove_reversion(base, dt)
    assert fixed.turn_on_bias_std == released.turn_on_bias_std == hypot(start, sigma)
    assert fixed.bias_std == released.bias_std == fixed.bias_random_walk_density == 0
    assert fixed.bias_correlation_time is released.bias_correlation_time is None
    drive = released.bias_random_walk_density
    assert isinstance(drive, float)
    assert drive**2 * dt == pytest.approx(-sigma**2 * expm1(-2 * dt / correlation), rel=1e-12, abs=0)
####


def test_shared_ensemble_cannot_be_changed_by_a_report() -> None:
    axis = AxisConfig(white_noise_density=0.01)
    example = projection(axis, 0.01, 100)
    for array in (
        example.allan_deviation, example.rms, example.integral_quantiles, *example.variance.values()
    ):
        with pytest.raises(ValueError):
            array.flat[0] = float("nan")
        ####
    ####
    np.testing.assert_allclose(projection(axis, 0.01, 100).allan_deviation, 0.01)
####
