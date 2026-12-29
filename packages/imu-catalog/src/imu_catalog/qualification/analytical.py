"""Common additive Allan kernels used by source screens, fitting and catalog plots."""

import numpy as np

from imu_error_model.config import AxisConfig, ImuConfig, ProfileDocument
from imu_error_model.processes import flicker_component_parameters
from .transitions import density_covariance


def ou_variance(tau: np.ndarray, time: float, sigma: float | np.ndarray) -> np.ndarray:
    """Eq. 6, OU block difference. Series avoids cancellation near zero."""
    x = tau / time
    d = -np.expm1(-x)
    return sigma**2 * np.where(x < 0.001, x * (2 / 3 + x * (-0.5 + x * 7 / 30)), (2 * (x - d) - d * d) / x**2)
####




def components(axis: AxisConfig, tau: np.ndarray) -> dict[str, np.ndarray]:
    """Independent Allan variances in SI. Keys W, F, R and G denote white, flicker, walk and drift.

    Arrays are indexed by axis and averaging time. Identical axis rows
    may be broadcast when one coefficient describes the whole triad.
    """
    terms = {"W": density_covariance(axis).diagonal()[:, None] / tau}
    if np.any(axis.flicker_bias_std):
        terms["F"] = np.asarray(
            sum(
                ou_variance(tau, t, s[:, None] if np.ndim(s) else s)
                for t, s in zip(*flicker_component_parameters(axis), strict=True)
            )
        )
    ####
    if np.any(axis.bias_random_walk_density):
        terms["R"] = np.broadcast_to(axis.bias_random_walk_density, (3,))[:, None] ** 2 * tau / 3
    ####
    if np.any(axis.bias_std):
        s = np.broadcast_to(axis.bias_std, (3,))[:, None]
        if axis.bias_correlation_time:
            terms["G"] = s**2 * ou_variance(tau, axis.bias_correlation_time, 1.0)
        else:
            terms["R"] = s**2 * tau / 3
        ####
    ####
    return terms
####




def prediction(
    config: ImuConfig | ProfileDocument, sensor: str, axis: str, times: tuple[float, ...]
) -> tuple[float, ...]:
    """Compute continuous additive deviation in SI, respecting unnamed axes."""
    if sensor not in ("gyro", "accel") or axis not in ("X", "Y", "Z", "unspecified"):
        raise ValueError("Unknown channel or axis")
    ####
    channel = config.gyroscope if sensor == "gyro" else config.accelerometer
    y = np.sqrt(sum(components(channel, np.asarray(times)).values()))
    if axis == "unspecified":
        if not np.all(y == y[0]):
            return ()
        ####
        return tuple(map(float, y[0]))
    ####
    return tuple(map(float, y["XYZ".index(axis)]))
####
