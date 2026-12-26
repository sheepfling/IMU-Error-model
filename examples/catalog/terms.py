"""Shared baseline mechanism and evidence labels for the website and research audit."""

from typing import Any

import numpy as np

from imu_error_model import AxisConfig


def cross(matrix):
    if matrix is None:
        return False
    ####
    a = np.array(matrix)
    return bool(np.any(a - np.diag(a.diagonal())))
####




def terms(axis: AxisConfig, sensor: str, params: dict[str, Any], noise: str) -> dict[str, str]:
    def status(value, key: str | None = None) -> str:
        if value is None:
            return "disabled · unset"
        ####
        if not np.any(value):
            return "disabled · zero"
        ####
        param = params.get(sensor + "_" + key, params.get(key)) if key else None
        return param.evidence.value if param else "assumed"
    ####


    drift = axis.bias_correlation_time is not None
    return {
        "white": noise if np.any(axis.noise_covariance) or axis.white_noise_density else "disabled · zero",
        "fixed_bias": "no independent field",
        "turn_on": status(axis.turn_on_bias_std, "start"),
        "gauss_markov": status(axis.bias_std, "bias") if drift else "disabled · no time constant",
        "correlation_s": status(axis.bias_correlation_time, "correlation"),
        "rate_random_walk": status(
            axis.bias_random_walk_density if drift or np.any(axis.bias_random_walk_density) else axis.bias_std,
            "bias_random_walk_density",
        ),
        "flicker": status(axis.flicker_bias_std),
        "scale": status(axis.scale_factor, "scale"),
        "scale_drift": "no independent field",
        "nonlinearity": status(axis.nonlinear_factor, "nonlinearity"),
        "misalignment": status(axis.misalignment_covariance or axis.misalignment_std),
        "thermal_bias": status(axis.thermal_bias_coefficient),
        "thermal_bias_quadratic": status(axis.thermal_bias_quadratic_coefficient),
        "thermal_scale": status(axis.thermal_scale_factor_coefficient),
        "thermal_noise": status(axis.thermal_noise_coefficient),
        "cross_axis": "assumed"
        if cross(axis.noise_covariance) or cross(axis.misalignment_covariance)
        else "disabled · no off-diagonals",
        "saturation": status(axis.measurement_range, "range") if axis.apply_clipping else "disabled · switch",
        "quantization": status(axis.quantization_step),
    }
####
